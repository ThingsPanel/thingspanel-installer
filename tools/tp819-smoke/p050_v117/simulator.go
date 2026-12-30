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
func reportFrom(phaseFile string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" || r.URL.EscapedPath() != "/api/v1/status" || r.URL.RawQuery != "" || r.URL.ForceQuery || r.Header.Get("Authorization") != "" || r.ContentLength != 0 || len(r.TransferEncoding) > 0 {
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
			body = `{"Consumption_W":600,"Production_W":900,"Pac_total_W":-300,"USOC":54,"IsSystemInstalled":1}`
		case "required-null":
			body = `{"Consumption_W":808,"Production_W":708,"Pac_total_W":308,"USOC":null,"IsSystemInstalled":1}`
		case "not-installed":
			body = `{"Consumption_W":809,"Production_W":709,"Pac_total_W":309,"USOC":89,"IsSystemInstalled":0}`
		case "http503":
			log.Print("P050_PHASE " + phase)
			http.Error(w, "synthetic unavailable", 503)
			return
		case "recovery":
			body = `{"Consumption_W":0,"Production_W":0,"Pac_total_W":240,"USOC":0,"IsSystemInstalled":1}`
		default:
			http.Error(w, "unknown fixture", 503)
			return
		}
		log.Print("P050_PHASE " + phase)
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprint(w, body)
	}
}
func main() {
	http.HandleFunc("/", reportFrom("/fixtures/phase"))
	log.Fatal(http.ListenAndServe(":8080", nil))
}
