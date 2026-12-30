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
	h := handler(p, 0, &counts{})
	for _, c := range []struct {
		m, u, auth string
		status     int
	}{
		{"GET", "/api/?path=secc%2Fport0%2Fmetering&reset=", "", 200},
		{"POST", "/api/?path=secc%2Fport0%2Fmetering&reset=", "", 403},
		{"GET", "/api/?path=secc%2Fport0%2Fmetering&reset=&extra=1", "", 403},
		{"GET", "/api/?path=secc%2Fport0%2Fmetering&reset=&reset=", "", 403},
		{"GET", "/api/?path=secc/port0/metering&reset=", "", 403},
		{"GET", "/%61pi/?path=secc%2Fport0%2Fmetering&reset=", "", 403},
		{"GET", "/other?path=secc%2Fport0%2Fmetering&reset=", "", 403},
		{"GET", "/api/?path=secc%2Fport0%2Fmetering&reset=", "Bearer synthetic", 403},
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
		r := httptest.NewRequest(http.MethodGet, "/api/?path=secc%2Fport0%2Fmetering&reset=", strings.NewReader("x"))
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
	a := httptest.NewRequest(http.MethodGet, target, nil)
	a.Header.Set("Apikey", "synthetic")
	denied := httptest.NewRecorder()
	h.ServeHTTP(denied, a)
	if denied.Code != 403 {
		t.Fatal("API key accepted")
	}
	r := httptest.NewRequest(http.MethodGet, "/api/?path=secc%2Fport0%2Fmetering&reset=", nil)
	w := httptest.NewRecorder()
	os.Remove(p)
	h.ServeHTTP(w, r)
	if w.Code != 503 {
		t.Fatal(w.Code)
	}
}
