//go:build linux || darwin

package control

import (
	"context"
	"crypto/subtle"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

func Authorized(r *http.Request, token []byte) bool {
	raw, ok := strings.CutPrefix(r.Header.Get("Authorization"), "Bearer ")
	return ok && len(token) >= 32 && subtle.ConstantTimeCompare([]byte(raw), token) == 1
}

const Route = "/v1/applications/node-red"

var versionFormat = regexp.MustCompile(`^v?[0-9]+\.[0-9]+\.[0-9]+([-+][a-zA-Z0-9.+_-]+)?$`)

type result struct {
	State   string `json:"state"`
	Version string `json:"version"`
}

func RegisterNodeRed(mux *http.ServeMux, token []byte) bool {
	manager, instance := os.Getenv("TP_NODE_RED_MANAGER"), os.Getenv("NR_INSTANCE_ID")
	if !filepath.IsAbs(manager) || instance == "" {
		return false
	}
	var lock sync.Mutex
	mux.HandleFunc(Route, func(w http.ResponseWriter, r *http.Request) {
		if !Authorized(r, token) {
			http.Error(w, "unauthorized", 401)
			return
		}
		if r.Method != http.MethodPost {
			http.Error(w, "POST required", 405)
			return
		}
		var req struct {
			Instance  string `json:"instance_id"`
			Operation string `json:"operation"`
		}
		dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, 4096))
		dec.DisallowUnknownFields()
		if r.URL.RawQuery != "" || dec.Decode(&req) != nil || dec.Decode(new(any)) != io.EOF || req.Instance != instance {
			http.Error(w, "invalid request", 400)
			return
		}
		switch req.Operation {
		case "install", "enable", "disable", "upgrade", "uninstall", "status":
		default:
			http.Error(w, "invalid operation", 400)
			return
		}
		if !lock.TryLock() {
			http.Error(w, "operation in progress", 409)
			return
		}
		defer lock.Unlock()
		// Once a change starts, let the manager finish rollback even if the caller disconnects.
		parent, timeout := r.Context(), 3*time.Minute
		if req.Operation != "status" {
			parent, timeout = context.WithoutCancel(parent), 15*time.Minute
		}
		ctx, cancel := context.WithTimeout(parent, timeout)
		defer cancel()
		res, ok := runManager(ctx, manager, req.Operation)
		if !ok {
			http.Error(w, "manager failed", 502)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(res)
	})
	return true
}

func runManager(ctx context.Context, manager, op string) (result, bool) {
	var res result
	if op != "status" && exec.CommandContext(ctx, manager, op).Run() != nil {
		return res, false
	}
	out, err := exec.CommandContext(ctx, manager, "status").Output()
	if err != nil {
		return res, false
	}
	res.State = strings.TrimSpace(string(out))
	switch res.State {
	case "uninstalled":
		return res, true
	case "enabled", "disabled", "failed":
	default:
		return res, false
	}
	version, err := exec.CommandContext(ctx, manager, "version").Output()
	res.Version = strings.TrimSpace(string(version))
	return res, err == nil && (res.Version == "" || versionFormat.MatchString(res.Version))
}
