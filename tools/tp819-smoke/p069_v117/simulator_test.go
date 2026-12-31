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
	h := reportFrom(file, "P069_PHASE ")
	for _, phase := range []string{"baseline", "wrong", "missing", "recovery"} {
		if e := os.WriteFile(file, []byte(phase), 0600); e != nil {
			t.Fatal(e)
		}
		req := httptest.NewRequest("GET", "/properties/report", nil)
		w := httptest.NewRecorder()
		h(w, req)
		if w.Code != 200 {
			t.Fatal(phase, w.Code)
		}
		var obj map[string]any
		if e := json.Unmarshal(w.Body.Bytes(), &obj); e != nil {
			t.Fatal(e)
		}
		fields := obj["properties"].(map[string]any)
		switch phase {
		case "baseline":
			if obj["sn"] != "FAKE-OWNER001" || fields["packInputPower"] != float64(340) || fields["outputPackPower"] != float64(90) {
				t.Fatal(phase)
			}
		case "wrong":
			if obj["sn"] != "FAKE-OTHER001" {
				t.Fatal(phase)
			}
		case "missing":
			if _, ok := obj["sn"]; ok {
				t.Fatal(phase)
			}
		case "recovery":
			if obj["sn"] != "FAKE-OWNER001" || fields["packInputPower"] != float64(0) || fields["outputPackPower"] != float64(240) {
				t.Fatal(phase)
			}
		}
	}
	if err := os.WriteFile(file, []byte("unavailable"), 0600); err != nil {
		t.Fatal(err)
	}
	w503 := httptest.NewRecorder()
	h(w503, httptest.NewRequest("GET", "/properties/report", nil))
	if w503.Code != 503 {
		t.Fatal("expected true 503", w503.Code)
	}
	for _, r := range []*http.Request{
		httptest.NewRequest("POST", "/properties/report", nil),
		httptest.NewRequest("GET", "/properties/report?x=1", nil),
		httptest.NewRequest("GET", "/properties/report?", nil),
		httptest.NewRequest("GET", "/other", nil),
		httptest.NewRequest("GET", "/properties/report", strings.NewReader("bad")),
	} {
		w := httptest.NewRecorder()
		h(w, r)
		if w.Code != 400 {
			t.Fatal(r.Method, r.URL, w.Code)
		}
	}
	r := httptest.NewRequest("GET", "/properties/report", nil)
	r.Header.Set("Authorization", "Bearer synthetic")
	w := httptest.NewRecorder()
	h(w, r)
	if w.Code != 400 {
		t.Fatal("accepted auth")
	}
}
