// Synthetic, independently isolated test fixture; no upstream forwarding.
package main

import (
	"encoding/json"
	"fmt"
	"log"
	"net/http"
	"os"
	"sync/atomic"
	"time"
)

const target = "/api/?path=secc%2Fport0%2Fmetering&reset="

type counts struct{ stale [2]atomic.Int64 }

func handler(statePath string, model int, c *counts) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" || r.RequestURI != target || r.URL.IsAbs() || r.URL.RawPath != "" || r.Header.Get("Authorization") != "" || r.Header.Get("Apikey") != "" || r.ContentLength != 0 || len(r.TransferEncoding) != 0 {
			w.WriteHeader(403)
			return
		}
		var state struct{ Phase string }
		b, e := os.ReadFile(statePath)
		if e != nil || json.Unmarshal(b, &state) != nil {
			w.WriteHeader(503)
			return
		}
		values := [2][3]string{{"53210", "12456", "7650"}, {"108760", "27123", "15920"}}
		ts := time.Now().UTC()
		switch state.Phase {
		case "baseline":
		case "stale":
			ts = ts.Add(-10 * time.Minute)
			values[model] = [3]string{"99990", "99999", "9999"}
			c.stale[model].Add(1)
		case "recovery":
			values[model] = [3]string{"0", []string{"12457", "27124"}[model], "0"}
		default:
			w.WriteHeader(503)
			return
		}
		v := values[model]
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprintf(w, `{"meter":{"available":"1"},"timestamp":%q,"power":{"active_total":{"actual":%q}},"energy":{"active_total":{"actual":%q}},"current":{"ac":{"l1":{"actual":%q}}}}`, ts.Format(time.RFC3339Nano), v[0], v[1], v[2])
	})
}
func main() {
	c := &counts{}
	// Counter bound only to simulator loopback, never the connector-facing port.
	go func() {
		srv := http.Server{Addr: "127.0.0.1:18083", ReadHeaderTimeout: 5 * time.Second, Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.Method != "GET" || r.RequestURI != "/stale-count" || r.ContentLength != 0 {
				w.WriteHeader(403)
				return
			}
			fmt.Fprintf(w, `{"cPH2":%d,"cPmu2-Pro":%d}`, c.stale[0].Load(), c.stale[1].Load())
		})}
		log.Fatal(srv.ListenAndServe())
	}()
	go func() {
		srv := http.Server{Addr: ":18082", Handler: handler("/fixtures/state.json", 1, c), ReadHeaderTimeout: 5 * time.Second}
		log.Fatal(srv.ListenAndServe())
	}()
	srv := http.Server{Addr: ":18081", Handler: handler("/fixtures/state.json", 0, c), ReadHeaderTimeout: 5 * time.Second}
	log.Fatal(srv.ListenAndServe())
}
