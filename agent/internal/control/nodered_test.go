//go:build linux || darwin

package control

import (
	"context"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestNodeRed(t *testing.T) {
	token := strings.Repeat("z", 32)
	dir := t.TempDir()
	manager := filepath.Join(dir, "manager")
	calls := filepath.Join(dir, "calls")
	t.Setenv("LOG", calls)
	t.Setenv("NR_INSTANCE_ID", "demo")
	t.Setenv("TP_NODE_RED_MANAGER", "relative")
	mux := http.NewServeMux()
	if RegisterNodeRed(mux, []byte(token)) {
		t.Fatal("relative path accepted")
	}
	if err := os.WriteFile(manager, []byte(`#!/bin/sh
set -eu
test "$#" = 1
echo "$1" >> "$LOG"
case "$1" in
status) echo "${STATE:-enabled}";;
version) echo "$VERSION_TEST";;
*) echo private-output;;
esac
`), 0700); err != nil {
		t.Fatal(err)
	}
	t.Setenv("TP_NODE_RED_MANAGER", manager)
	t.Setenv("STATE", "enabled")
	t.Setenv("VERSION_TEST", "4.1.10")
	if !RegisterNodeRed(mux, []byte(token)) {
		t.Fatal("not registered")
	}
	check := func(method, auth, body string, code int) string {
		t.Helper()
		req := httptest.NewRequest(method, Route, strings.NewReader(body))
		req.Header.Set("Authorization", "Bearer "+auth)
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, req)
		if w.Code != code || strings.Contains(w.Body.String(), "private-output") {
			t.Fatalf("%d %q", w.Code, w.Body.String())
		}
		return strings.TrimSpace(w.Body.String())
	}
	const body = `{"instance_id":"demo","operation":"status"}`
	check("POST", "", body, 401)
	check("POST", token+"x", body, 401)
	check("GET", token, body, 405)
	for _, bad := range []string{body + "{}", body + strings.Repeat(" ", 4096), strings.Replace(body, "demo", "other", 1), strings.Replace(body, "status", "exec", 1), strings.Replace(body, "status", "version", 1), strings.Replace(body, "}", `,"port":1881}`, 1), strings.Replace(body, "}", `,"script":"other"}`, 1)} {
		check("POST", token, bad, 400)
	}
	if _, err := os.Stat(calls); !os.IsNotExist(err) {
		t.Fatal("unauthorized manager call")
	}
	expected := ""
	for _, op := range []string{"status", "enable", "disable", "upgrade", "install", "uninstall"} {
		if op != "status" {
			expected += op + "\n"
		}
		want := `{"state":"enabled","version":"4.1.10"}`
		expected += "status\n"
		if op == "uninstall" {
			t.Setenv("STATE", "uninstalled")
			want = `{"state":"uninstalled","version":""}`
		} else {
			expected += "version\n"
		}
		if got := check("POST", token, strings.Replace(body, "status", op, 1), 200); got != want {
			t.Fatal(got)
		}
	}
	if log, err := os.ReadFile(calls); err != nil || string(log) != expected {
		t.Fatalf("unexpected calls %q", log)
	}
	t.Setenv("STATE", "private-output")
	check("POST", token, body, 502)
	t.Setenv("STATE", "enabled")
	t.Setenv("VERSION_TEST", "")
	for _, op := range []string{"upgrade", "install"} {
		ctx, cancel := context.WithCancel(context.Background())
		r := httptest.NewRequest("POST", Route, strings.NewReader(strings.Replace(body, "status", op, 1))).WithContext(ctx)
		r.Header.Set("Authorization", "Bearer "+token)
		cancel()
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, r)
		if w.Code != 200 || strings.TrimSpace(w.Body.String()) != `{"state":"enabled","version":""}` {
			t.Fatalf("cancelled %s: %d %s", op, w.Code, w.Body.String())
		}
	}
	t.Setenv("VERSION_TEST", "private-output")
	check("POST", token, body, 502)
}
