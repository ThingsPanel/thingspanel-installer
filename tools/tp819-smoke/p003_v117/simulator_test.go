package main

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestStrictReadOnlyFixture(t *testing.T) {
	p := filepath.Join(t.TempDir(), "state.json")
	if err := os.WriteFile(p, []byte(`{"phase":"baseline"}`), 0600); err != nil {
		t.Fatal(err)
	}
	h := handler(p)
	for _, c := range []struct {
		m, u, auth string
		status     int
	}{
		{"GET", "/api.php?get=currentstate", "", 200},
		{"POST", "/api.php?get=currentstate", "", 403},
		{"GET", "/api.php?get=currentstate&extra=1", "", 403},
		{"GET", "/api.php?get=currentstate&get=currentstate", "", 403},
		{"GET", "/api.php?get=%63urrentstate", "", 403},
		{"GET", "/%61pi.php?get=currentstate", "", 403},
		{"GET", "/other?get=currentstate", "", 403},
		{"GET", "/api.php?get=currentstate", "Bearer synthetic", 403},
	} {
		r := httptest.NewRequest(c.m, c.u, nil)
		if c.auth != "" {
			r.Header.Set("Authorization", c.auth)
		}
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != c.status {
			t.Fatalf("%s %s got %d", c.m, c.u, w.Code)
		}
	}
	for _, chunked := range []bool{false, true} {
		r := httptest.NewRequest(http.MethodGet, "/api.php?get=currentstate", strings.NewReader("x"))
		if chunked {
			r.ContentLength = -1
			r.TransferEncoding = []string{"chunked"}
		}
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != 403 {
			t.Fatal("body accepted", w.Code)
		}
	}
	r := httptest.NewRequest(http.MethodGet, "/api.php?get=currentstate", nil)
	w := httptest.NewRecorder()
	os.Remove(p)
	h.ServeHTTP(w, r)
	if w.Code != 503 {
		t.Fatal(w.Code)
	}
}
