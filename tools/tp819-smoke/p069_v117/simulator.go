package main

import (
	"fmt"
	"log"
	"net/http"
	"os"
	"strings"
)

// Only the fixture runner changes phase via its private read-only mount.
// No HTTP control endpoint and no real vendor network.
func reportFrom(phaseFile, logPrefix string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" || r.URL.Path != "/properties/report" || r.URL.RawQuery != "" || r.URL.ForceQuery || r.Header.Get("Authorization") != "" || r.ContentLength != 0 || len(r.TransferEncoding) > 0 {
			http.Error(w, "unsupported request", 400)
			return
		}
		b, e := os.ReadFile(phaseFile)
		if e != nil {
			http.Error(w, "fixture unavailable", 503)
			return
		}
		phase := strings.TrimSpace(string(b))
		var body string
		switch phase {
		case "baseline":
			body = `{"sn":"FAKE-OWNER001","properties":{"packInputPower":340,"outputPackPower":90,"electricLevel":57,"BatVolt":4975,"packNum":2}}`
		case "wrong":
			body = `{"sn":"FAKE-OTHER001","properties":{"packInputPower":808,"outputPackPower":708,"electricLevel":88,"BatVolt":5088,"packNum":8}}`
		case "missing":
			body = `{"properties":{"packInputPower":809,"outputPackPower":709,"electricLevel":89,"BatVolt":5089,"packNum":9}}`
		case "unavailable":
			log.Print(logPrefix + phase)
			http.Error(w, "fixture unavailable", 503)
			return
		case "recovery":
			body = `{"sn":"FAKE-OWNER001","properties":{"packInputPower":0,"outputPackPower":240,"electricLevel":0,"BatVolt":4925,"packNum":1}}`
		default:
			http.Error(w, "unknown fixture", 503)
			return
		}
		log.Print(logPrefix + phase)
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprint(w, body)
	}
}
func main() {
	go func() { log.Fatal(http.ListenAndServe(":8081", reportFrom("/fixtures/phase", "P069_PROBE_PHASE "))) }()
	log.Fatal(http.ListenAndServe(":8080", reportFrom("/fixtures/phase", "P069_PHASE ")))
}
