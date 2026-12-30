// Synthetic fixture only, no requests to any upstream or real charger.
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

const target = "/rpc/charger_info.get"

type counts struct{ missing, http503, sequence [2]atomic.Int64 }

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
		w.Header().Set("Content-Type", "application/json")
		switch state.Phase {
		case "baseline":
			fmt.Fprint(w, []string{
				`{"instant_power":3600,"session_energy":1200.5,"charging_time":600,"charger_state":"C","temperature":31.7}`,
				`{"instant_power":10800,"session_energy":4200.75,"charging_time":1350,"charger_state":"C","temperature":39.25}`,
			}[model])
		case "fault":
			if c.sequence[model].Add(1)%2 == 1 {
				// Missing REQUIRED charging_time: none of the other sentinel data may be written.
				c.missing[model].Add(1)
				fmt.Fprint(w, `{"instant_power":9999,"session_energy":9999,"charger_state":"F","temperature":9999}`)
			} else {
				c.http503[model].Add(1)
				w.WriteHeader(503)
			}
		case "recovery":
			fmt.Fprint(w, []string{
				`{"instant_power":0,"session_energy":0,"charging_time":0,"charger_state":"A","temperature":30.5}`,
				`{"instant_power":0,"session_energy":0,"charging_time":0,"charger_state":"B","temperature":38.25}`,
			}[model])
		default:
			w.WriteHeader(503)
		}
	})
}
func main() {
	c := &counts{}
	// Management counter only on simulator loopback, not on the connector-facing ports.
	go func() {
		srv := http.Server{Addr: "127.0.0.1:18083", ReadHeaderTimeout: 5 * time.Second, Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.Method != "GET" || r.RequestURI != "/fault-count" || r.ContentLength != 0 {
				w.WriteHeader(403)
				return
			}
			fmt.Fprintf(w, `{"1P7K":{"missing":%d,"http503":%d},"3P22K":{"missing":%d,"http503":%d}}`, c.missing[0].Load(), c.http503[0].Load(), c.missing[1].Load(), c.http503[1].Load())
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
