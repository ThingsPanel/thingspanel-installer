// Original synthetic fixture only. No real devices, no write or control route.
package main

import (
	"fmt"
	"log"
	"net/http"
)

func main() {
	http.HandleFunc("/properties/report", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" || r.URL.RawQuery != "" || r.Header.Get("Authorization") != "" || r.ContentLength > 0 {
			w.WriteHeader(400)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprint(w, `{"sn":"FAKE-OWNER001","properties":{"packInputPower":340,"outputPackPower":90,"electricLevel":57,"BatVolt":4975,"packNum":2}}`)
	})
	log.Fatal(http.ListenAndServe(":8080", nil))
}
