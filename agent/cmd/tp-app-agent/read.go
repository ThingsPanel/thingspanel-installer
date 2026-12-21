//go:build linux || darwin

package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"syscall"
	"time"
)

type editor struct {
	Config struct {
		Labels map[string]string
		Env    []string
	}
	State struct {
		Running bool
		Status  string
		Health  struct{ Status string }
	}
}

func (e editor) read(project, op string) (string, bool) {
	labels := e.Config.Labels
	if labels["com.docker.compose.project"] != project || labels["com.docker.compose.service"] != "editor" || !slices.Contains(e.Config.Env, "NR_INSTANCE_ID="+project) {
		return "", false
	}
	if op == "version" {
		return labels["io.thingspanel.integration.version"], true
	}
	if e.State.Running && e.State.Health.Status == "healthy" {
		return "enabled", true
	}
	if e.State.Status == "exited" {
		return "disabled", true
	}
	return "failed", true
}

// The shell wrapper falls back to the package manager on unsupported Docker setups.
func readInstance(op string) bool {
	project, root := os.Getenv("NR_INSTANCE_ID"), os.Getenv("NR_STATE_ROOT")
	if (op != "status" && op != "version") || !filepath.IsAbs(root) || project == "thingspanel-node-red" || !regexp.MustCompile("^[a-z0-9][a-z0-9_-]{0,62}$").MatchString(project) {
		return false
	}
	lock, err := os.OpenFile(filepath.Join(root, project+".lock"), os.O_CREATE|os.O_WRONLY, 0600)
	if err != nil {
		return false
	}
	defer lock.Close()
	if syscall.Flock(int(lock.Fd()), syscall.LOCK_SH) != nil {
		return false
	}
	client := http.Client{Timeout: time.Second, Transport: &http.Transport{DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
		return (&net.Dialer{}).DialContext(ctx, "unix", "/var/run/docker.sock")
	}}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	get := func(path string, out any) bool {
		resp, err := client.Get("http://localhost/containers/" + path)
		if err != nil {
			return false
		}
		defer resp.Body.Close()
		return resp.StatusCode == 200 && json.NewDecoder(io.LimitReader(resp.Body, 2<<20)).Decode(out) == nil
	}
	filters, _ := json.Marshal(map[string][]string{"label": {"com.docker.compose.project=" + project, "com.docker.compose.service=editor"}})
	var rows []struct{ ID string }
	if !get("json?all=1&filters="+url.QueryEscape(string(filters)), &rows) || rows == nil {
		return false
	}
	if len(rows) == 0 {
		if op == "status" {
			fmt.Println("uninstalled")
		}
		return true
	}
	if len(rows) != 1 || !regexp.MustCompile("^[0-9a-f]{64}$").MatchString(rows[0].ID) {
		return false
	}
	var e editor
	if !get(rows[0].ID+"/json", &e) {
		return false
	}
	value, ok := e.read(project, op)
	if ok {
		fmt.Println(value)
	}
	return ok
}
