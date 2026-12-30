package main

import (
	"encoding/json"
	"log"
	"net/http"
	"sync/atomic"
)

func main() {
	var count atomic.Int64
	http.HandleFunc("GET /getOutputData", func(w http.ResponseWriter, r *http.Request) {
		n := count.Add(1)
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"message": "SUCCESS", "deviceId": "TP819-EZ1-LAB",
			"data": map[string]any{"p1": 120 + n, "p2": 200, "te1": 12, "te2": 23},
		})
	})
	http.HandleFunc("GET /count", func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(map[string]int64{"requests": count.Load()})
	})
	log.Fatal(http.ListenAndServe(":8080", nil))
}
