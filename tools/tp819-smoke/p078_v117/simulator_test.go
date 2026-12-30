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
		{"GET", "/rpc/charger_info.get", "", 200},
		{"POST", "/rpc/charger_info.get", "", 403},
		{"GET", "/rpc/charger_info.get?extra=1", "", 403},
		{"GET", "/rpc/charger_info.get?x=", "", 403},
		{"GET", "/rpc/Charger_info.Get", "", 403},
		{"GET", "/rpc/%63harger_info.get", "", 403},
		{"GET", "/other", "", 403},
		{"GET", "/rpc/charger_info.get", "Bearer synthetic", 403},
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
		r := httptest.NewRequest(http.MethodGet, "/rpc/charger_info.get", strings.NewReader("x"))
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
	r := httptest.NewRequest(http.MethodGet, "/rpc/charger_info.get", nil)
	w := httptest.NewRecorder()
	os.Remove(p)
	h.ServeHTTP(w, r)
	if w.Code != 503 {
		t.Fatal(w.Code)
	}
}
