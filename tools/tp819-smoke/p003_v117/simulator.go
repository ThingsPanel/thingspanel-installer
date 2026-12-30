// Synthetic fixture only. Reject any request other than the documented read.
package main

import (
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"time"
)

func handler(statePath string) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" || r.RequestURI != "/api.php?get=currentstate" || r.URL.IsAbs() || r.URL.RawPath != "" || r.Header.Get("Authorization") != "" || r.ContentLength != 0 || len(r.TransferEncoding) != 0 {
			w.WriteHeader(403)
			return
		}
		var state struct{ Phase string }
		b, e := os.ReadFile(statePath)
		if e != nil || json.Unmarshal(b, &state) != nil || (state.Phase != "baseline" && state.Phase != "recovery") {
			w.WriteHeader(503)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		if state.Phase == "baseline" {
			fmt.Fprint(w, `{"logtime":"2026-01-03 11:11:11","2913":{"0":-170,"3":300},"1634":{"0":1000},"1121":{"1":-600},"1074":{"1":48}}`)
		} else {
			fmt.Fprint(w, `{"logtime":"2026-01-03 11:11:21","2913":{"0":0,"3":0},"1634":{"0":800},"1121":{"1":400},"1074":{"1":49}}`)
		}
	})
}

func main() {
	srv := http.Server{Addr: ":18081", Handler: handler("/fixtures/state.json"), ReadHeaderTimeout: 5 * time.Second}
	if srv.ListenAndServe() != nil {
		os.Exit(1)
	}
}
