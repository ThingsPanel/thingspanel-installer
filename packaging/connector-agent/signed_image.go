//go:build linux

package agent

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"regexp"
	"runtime"
	"strings"
	"sync"
	"time"
)

const maxArchiveBytes = 512 << 20

var archiveTag = regexp.MustCompile(`^plugin-connectors-v[0-9]+\.[0-9]+\.[0-9]+$`)
var archiveID = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{0,62}$`)
var archiveHash = regexp.MustCompile(`^[0-9a-f]{64}$`)

func (e CatalogEntry) validDelivery() bool {
	return e.Delivery == "" || (e.Delivery == "on-demand" && e.ImagePlatform == "linux/"+runtime.GOARCH &&
		archiveTag.MatchString(e.releaseTag) && archiveID.MatchString(e.ID) && archiveHash.MatchString(e.ArchiveSHA) &&
		e.ArchiveSize > 0 && e.ArchiveSize <= maxArchiveBytes)
}

var releaseClient = &http.Client{Timeout: 8 * time.Minute, CheckRedirect: func(req *http.Request, via []*http.Request) error {
	u := req.URL
	if len(via) > 4 || u.Scheme != "https" || u.User != nil || (u.Host != "github.com" && u.Host != "release-assets.githubusercontent.com" && u.Host != "objects.githubusercontent.com") {
		return errors.New("untrusted release redirect")
	}
	return nil
}}

// Only called after the Agent verifies a signed catalog and validates a managed prepare request.
// Nothing supplied by the caller can select the download host, archive digest or Docker operation.
func (engine *UnixDockerEngine) ensureSignedImage(ctx context.Context, e CatalogEntry, client *http.Client) error {
	if e.Delivery != "on-demand" || !e.validDelivery() || !validImageID(e.ImageID) {
		return ErrPreparationPolicy
	}
	var img dockerImage
	status, err := engine.call(ctx, http.MethodGet, "/images/"+url.PathEscape(e.ImageID)+"/json", nil, &img)
	if err != nil {
		return err
	}
	if status == http.StatusOK && img.ID == e.ImageID && img.OS == "linux" {
		return nil
	}
	if status != http.StatusNotFound {
		return ErrPreparationPolicy
	}
	location := fmt.Sprintf("https://github.com/ThingsPanel/thingspanel-installer/releases/download/%s/%s-image-linux-%s.tar", e.releaseTag, e.ID, runtime.GOARCH)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, location, nil)
	if err != nil {
		return err
	}
	resp, err := client.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return errImagePending
	}
	if resp.ContentLength >= 0 && resp.ContentLength != e.ArchiveSize {
		return ErrPreparationPolicy
	}
	file, err := os.CreateTemp("", "tp-verified-image-*")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	defer file.Close()
	h := sha256.New()
	n, err := io.Copy(io.MultiWriter(file, h), io.LimitReader(resp.Body, e.ArchiveSize+1))
	if err != nil || n < e.ArchiveSize {
		return errImagePending
	}
	if n != e.ArchiveSize || hex.EncodeToString(h.Sum(nil)) != e.ArchiveSHA {
		return ErrPreparationPolicy
	}
	if _, err = file.Seek(0, io.SeekStart); err != nil {
		return err
	}
	// Send the same verified descriptor to the local daemon, never an unverified network stream.
	load, err := http.NewRequestWithContext(ctx, http.MethodPost, "http://docker"+dockerPreparationAPI+"/images/load?quiet=1", io.LimitReader(file, n))
	if err != nil {
		return err
	}
	load.Header.Set("Content-Type", "application/x-tar")
	load.ContentLength = n
	loader := &http.Client{Transport: engine.client.Transport, CheckRedirect: engine.client.CheckRedirect, Timeout: 90 * time.Second}
	result, err := loader.Do(load)
	if err != nil {
		return err
	}
	defer result.Body.Close()
	body, err := io.ReadAll(io.LimitReader(result.Body, (1<<20)+1))
	if err != nil || len(body) > 1<<20 || result.StatusCode != http.StatusOK || strings.Contains(string(body), `"error":`) {
		return ErrPreparationPolicy
	}
	img, err = engine.inspectImage(ctx, e.ImageID)
	if err != nil || img.ID != e.ImageID || img.OS != "linux" {
		return ErrPreparationPolicy
	}
	return nil
}

// A slow download must outlive a single prepare RPC, but may never prepare
// a container or retain caller credentials in the background. A later retry
// rechecks the catalog and the loaded image before activating the plugin.
var errImagePending = errors.New("signed plugin image pending")

type imageJob struct {
	done chan struct{}
	err  error
}
type imageJobs struct {
	mu      sync.Mutex
	running map[string]*imageJob
}

func (jobs *imageJobs) wait(ctx context.Context, digest string, load func(context.Context) error) error {
	if ctx.Err() != nil {
		return errImagePending
	}
	jobs.mu.Lock()
	if jobs.running == nil {
		jobs.running = make(map[string]*imageJob)
	}
	job := jobs.running[digest]
	if job == nil {
		if len(jobs.running) >= 3 {
			jobs.mu.Unlock()
			return errImagePending
		}
		job = &imageJob{done: make(chan struct{})}
		jobs.running[digest] = job
		go func() {
			bg, cancel := context.WithTimeout(context.Background(), 10*time.Minute)
			defer cancel()
			job.err = load(bg)
			jobs.mu.Lock()
			delete(jobs.running, digest)
			close(job.done)
			jobs.mu.Unlock()
		}()
	}
	jobs.mu.Unlock()
	timer := time.NewTimer(35 * time.Second)
	defer timer.Stop()
	select {
	case <-job.done:
		return job.err
	case <-ctx.Done():
		return errImagePending
	case <-timer.C:
		return errImagePending
	}
}
