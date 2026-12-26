//go:build linux

package agent

import (
	"context"
	"crypto/sha256"
	"fmt"
	"io"
	"net/http"
	"os"
	"runtime"
	"strings"
	"testing"
	"time"
)

type imageTransport func(*http.Request) (*http.Response, error)

func (f imageTransport) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }
func imageResponse(code int, body string) *http.Response {
	return &http.Response{StatusCode: code, ContentLength: int64(len(body)), Body: io.NopCloser(strings.NewReader(body))}
}
func TestSignedImageDelivery(t *testing.T) {
	entry := CatalogEntry{ID: "fins", ImageID: "sha256:" + strings.Repeat("a", 64), Delivery: "on-demand", ArchiveSize: 6, ArchiveSHA: fmt.Sprintf("%x", sha256.Sum256([]byte("signed"))), ImagePlatform: "linux/" + runtime.GOARCH, releaseTag: "plugin-connectors-v1.0.0"}
	for _, tc := range []struct {
		initial bool
		body    string
		ok      bool
	}{{true, "", true}, {false, "signed", true}, {false, "forged", false}, {false, "short", false}, {false, "toolong", false}} {
		loaded := tc.initial
		fetches := 0
		engine := &UnixDockerEngine{client: &http.Client{Transport: imageTransport(func(r *http.Request) (*http.Response, error) {
			if r.Method == "GET" && strings.Contains(r.URL.Path, "/images/") {
				if !loaded {
					return imageResponse(404, ""), nil
				}
				return imageResponse(200, `{"Id":"`+entry.ImageID+`","Os":"linux"}`), nil
			}
			if r.Method == "POST" && strings.HasSuffix(r.URL.Path, "/images/load") {
				data, err := io.ReadAll(r.Body)
				if err != nil || string(data) != "signed" || !tc.ok {
					t.Fatal("unverified bytes reached daemon")
				}
				loaded = true
				return imageResponse(200, "{}"), nil
			}
			t.Fatal("unexpected operation")
			return nil, nil
		})}}
		downloader := &http.Client{Transport: imageTransport(func(r *http.Request) (*http.Response, error) {
			fetches++
			if r.URL.Scheme != "https" || r.URL.Host != "github.com" || !strings.HasSuffix(r.URL.Path, "/plugin-connectors-v1.0.0/fins-image-linux-"+runtime.GOARCH+".tar") {
				t.Fatal(r.URL)
			}
			return imageResponse(200, tc.body), nil
		})}
		err := engine.ensureSignedImage(context.Background(), entry, downloader)
		if (err == nil) != tc.ok || loaded != tc.ok || (fetches == 0) != tc.initial {
			t.Fatalf("%+v: %v loaded=%t downloads=%d", tc, err, loaded, fetches)
		}
	}
	invalid := entry
	invalid.releaseTag = "../invalid"
	if invalid.validDelivery() {
		t.Fatal("invalid release accepted")
	}
	invalid = entry
	invalid.ID = "one/other"
	if invalid.validDelivery() {
		t.Fatal("invalid id accepted")
	}
	invalid = entry
	invalid.ArchiveSize = maxArchiveBytes + 1
	if invalid.validDelivery() {
		t.Fatal("oversize accepted")
	}
	for _, u := range []string{"http://github.com/file", "https://elsewhere.invalid/file", "https://user@github.com/file"} {
		r, _ := http.NewRequest("GET", u, nil)
		if releaseClient.CheckRedirect(r, nil) == nil {
			t.Fatal("unsafe redirect accepted")
		}
	}
}

func TestImageJobSurvivesRPCAndCoalesces(t *testing.T) {
	var jobs imageJobs
	started, finish := make(chan struct{}), make(chan struct{})
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	first := make(chan error, 1)
	go func() {
		first <- jobs.wait(ctx, "digest", func(bg context.Context) error {
			close(started)
			<-finish
			return bg.Err()
		})
	}()
	<-started
	cancel()
	if err := <-first; err != errImagePending || statusFor(err) != 503 {
		t.Fatal("request did not yield retryable status")
	}
	jobs.mu.Lock()
	job := jobs.running["digest"]
	jobs.mu.Unlock()
	if job == nil {
		t.Fatal("request cancellation stopped background transfer")
	}
	ctx2, cancel2 := context.WithTimeout(context.Background(), 50*time.Millisecond)
	defer cancel2()
	if jobs.wait(ctx2, "digest", func(context.Context) error { return nil }) != errImagePending {
		t.Fatal("retry started another transfer")
	}
	close(finish)
	<-job.done
	if job.err != nil {
		t.Fatal(job.err)
	}
	jobs.mu.Lock()
	defer jobs.mu.Unlock()
	if len(jobs.running) != 0 {
		t.Fatal("finished transfer still registered")
	}
}

func TestArchiveRetryAndResume(t *testing.T) {
	for _, tc := range []struct {
		name, header, body string
		status             int
		ok                 bool
	}{
		{"resume", "bytes 3-5/6", "ned", 206, true},
		{"ignored", "", "signed", 200, true},
		{"wrong offset", "bytes 2-4/6", "ned", 206, false},
		{"wrong total", "bytes 3-5/8", "ned", 206, false},
		{"wrong digest", "bytes 3-5/6", "bad", 206, false},
		{"oversized", "bytes 3-5/6", "nedd", 206, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			f, err := os.CreateTemp(t.TempDir(), "archive")
			if err != nil {
				t.Fatal(err)
			}
			defer f.Close()
			attempts := 0
			c := &http.Client{Transport: imageTransport(func(req *http.Request) (*http.Response, error) {
				attempts++
				switch attempts {
				case 1:
					return nil, io.ErrUnexpectedEOF
				case 2:
					return imageResponse(503, "unavailable"), nil
				case 3:
					r := imageResponse(200, "sig")
					r.ContentLength = 6
					return r, nil
				case 4:
					if req.Header.Get("Range") != "bytes=3-" || req.Header.Get("Accept-Encoding") != "identity" {
						t.Fatal("missing range")
					}
					r := imageResponse(tc.status, tc.body)
					r.Header = http.Header{"Content-Range": []string{tc.header}}
					return r, nil
				default:
					t.Fatal("retried after definitive result")
					return nil, nil
				}
			})}
			e := CatalogEntry{ID: "fins", ArchiveSize: 6, ArchiveSHA: fmt.Sprintf("%x", sha256.Sum256([]byte("signed")))}
			err = fetchArchive(context.Background(), c, "https://github.com/example", e, f, 0)
			if (err == nil) != tc.ok || attempts != 4 {
				t.Fatalf("%d attempts, err=%v", attempts, err)
			}
			if tc.ok {
				b, err := io.ReadAll(f)
				if err != nil || string(b) != "signed" {
					t.Fatal("wrong verified content")
				}
			}
		})
	}
}
func TestArchiveRetryBound(t *testing.T) {
	f, err := os.CreateTemp(t.TempDir(), "archive")
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	attempts := 0
	c := &http.Client{Transport: imageTransport(func(*http.Request) (*http.Response, error) { attempts++; return nil, io.ErrUnexpectedEOF })}
	if fetchArchive(context.Background(), c, "https://github.com/example", CatalogEntry{}, f, 0) != errImagePending || attempts != 5 {
		t.Fatal("unbounded retry")
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if fetchArchive(ctx, c, "https://github.com/example", CatalogEntry{}, f, 0) != context.Canceled || attempts != 5 {
		t.Fatal("cancellation ignored")
	}
}
