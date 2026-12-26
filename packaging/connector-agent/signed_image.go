//go:build linux

package agent

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"log"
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
	file, err := os.CreateTemp("", "tp-verified-image-*")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	defer file.Close()
	if err = fetchArchive(ctx, client, location, e, file, time.Second); err != nil {
		return err
	}
	n := e.ArchiveSize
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

// Retry only transport and temporary service failures. A partial download
// belongs to this job alone and is never exposed to Docker before verification.
func fetchArchive(ctx context.Context, client *http.Client, location string, entry CatalogEntry, file *os.File, backoff time.Duration) error {
	ctx, cancel := context.WithTimeout(ctx, 8*time.Minute)
	defer cancel()
	for attempt := 0; attempt < 5; attempt++ {
		if err := ctx.Err(); err != nil {
			return err
		}
		offset, err := file.Seek(0, io.SeekEnd)
		if err != nil {
			return err
		}
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, location, nil)
		if err != nil {
			return err
		}
		req.Header.Set("Accept-Encoding", "identity")
		if offset > 0 {
			req.Header.Set("Range", fmt.Sprintf("bytes=%d-", offset))
		}
		resp, err := client.Do(req)
		reason := "transport"
		if err == nil {
			err = writeArchivePart(resp, file, offset, entry.ArchiveSize)
			resp.Body.Close()
			if err == nil {
				if _, err = file.Seek(0, io.SeekStart); err != nil {
					return err
				}
				h := sha256.New()
				n, err := io.Copy(h, file)
				if err != nil {
					return err
				}
				if n != entry.ArchiveSize || hex.EncodeToString(h.Sum(nil)) != entry.ArchiveSHA {
					log.Printf("plugin %s: archive integrity check failed", entry.ID)
					return ErrPreparationPolicy
				}
				_, err = file.Seek(0, io.SeekStart)
				return err
			}
			if !errors.Is(err, errImagePending) {
				return err
			}
			reason = fmt.Sprintf("HTTP %d or interrupted body", resp.StatusCode)
		}
		// Never log redirect URLs, proxy configuration or transport errors carrying signed URLs.
		log.Printf("plugin %s: download attempt %d/5 interrupted (%s)", entry.ID, attempt+1, reason)
		if attempt == 4 {
			break
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(backoff << attempt):
		}
	}
	return errImagePending
}

func writeArchivePart(resp *http.Response, file *os.File, offset, size int64) error {
	switch resp.StatusCode {
	case http.StatusPartialContent:
		if offset == 0 || resp.Header.Get("Content-Range") != fmt.Sprintf("bytes %d-%d/%d", offset, size-1, size) {
			return ErrPreparationPolicy
		}
	case http.StatusOK:
		if offset > 0 {
			// A server is allowed to ignore Range and return the whole asset.
			if err := file.Truncate(0); err != nil {
				return err
			}
			if _, err := file.Seek(0, io.SeekStart); err != nil {
				return err
			}
			offset = 0
		}
	default:
		if resp.StatusCode == http.StatusRequestTimeout || resp.StatusCode == http.StatusTooManyRequests || resp.StatusCode >= 500 {
			return errImagePending
		}
		return ErrPreparationPolicy
	}
	remaining := size - offset
	if remaining <= 0 || resp.ContentLength >= 0 && resp.ContentLength != remaining {
		return ErrPreparationPolicy
	}
	n, err := io.Copy(file, io.LimitReader(resp.Body, remaining+1))
	if n > remaining {
		return ErrPreparationPolicy
	}
	if n < remaining {
		return errImagePending
	}
	if err != nil {
		return err
	}
	return nil
}
