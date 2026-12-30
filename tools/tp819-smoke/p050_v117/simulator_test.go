package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestSyntheticWireContract(t *testing.T) {
	file := filepath.Join(t.TempDir(), "phase")
	h := reportFrom(file)
	for _, phase := range []string{"baseline", "required-null", "not-installed", "http503", "recovery"} {
		if e := os.WriteFile(file, []byte(phase), 0600); e != nil {
			t.Fatal(e)
		}
		req := httptest.NewRequest("GET", "/api/v1/status", nil)
		w := httptest.NewRecorder()
		h(w, req)
		if phase == "http503" {
			if w.Code != 503 {
				t.Fatal(phase, w.Code)
			}
			continue
		}
		if w.Code != 200 {
			t.Fatal(phase, w.Code)
		}
		var obj map[string]any
		if e := json.Unmarshal(w.Body.Bytes(), &obj); e != nil {
			t.Fatal(e)
		}
		switch phase {
		case "baseline":
			if obj["Consumption_W"] != float64(600) || obj["Pac_total_W"] != float64(-300) {
				t.Fatal(phase)
			}
		case "required-null":
			if obj["USOC"] != nil || obj["Consumption_W"] != float64(808) {
				t.Fatal(phase)
			}
		case "not-installed":
			if obj["IsSystemInstalled"] != float64(0) {
				t.Fatal(phase)
			}
		case "recovery":
			if obj["USOC"] != float64(0) || obj["Pac_total_W"] != float64(240) {
				t.Fatal(phase)
			}
		}
	}
	for _, r := range []*http.Request{
		httptest.NewRequest("POST", "/api/v1/status", nil),
		httptest.NewRequest("GET", "/api/v1/status?x=1", nil),
		httptest.NewRequest("GET", "/api/v1/status?", nil),
		httptest.NewRequest("GET", "/other", nil),
		httptest.NewRequest("GET", "/api/v1/%73tatus", nil),
		httptest.NewRequest("GET", "/api/v1/status", strings.NewReader("bad")),
	} {
		w := httptest.NewRecorder()
		h(w, r)
		if w.Code != 400 {
			t.Fatal(r.Method, r.URL, w.Code)
		}
	}
	r := httptest.NewRequest("GET", "/api/v1/status", nil)
	r.Header.Set("Authorization", "Bearer synthetic")
	w := httptest.NewRecorder()
	h(w, r)
	if w.Code != 400 {
		t.Fatal("accepted auth")
	}
}
