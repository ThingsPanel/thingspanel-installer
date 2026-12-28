// Disposable lab fixture server; no live device connectivity and no write API.
package main

import (
	"encoding/json"
	"github.com/gorilla/websocket"
	"log"
	"net/http"
	"strings"
	"time"
)

func evt(topic string, payload any) any { return map[string]any{"topic": topic, "payload": payload} }
func serve(port, typ, uid string, features []string, events []any) {
	mux := http.NewServeMux()
	mux.HandleFunc("/info/name", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" {
			w.WriteHeader(405)
			return
		}
		json.NewEncoder(w).Encode(map[string]any{"uid": uid, "name": uid, "type": typ, "display_type": typ + " synthetic"})
	})
	mux.HandleFunc("/info/features", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" {
			w.WriteHeader(405)
			return
		}
		json.NewEncoder(w).Encode(features)
	})
	mux.HandleFunc("/ws", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" {
			w.WriteHeader(405)
			return
		}
		up := websocket.Upgrader{}
		c, e := up.Upgrade(w, r, nil)
		if e != nil {
			return
		}
		defer c.Close()
		var buf strings.Builder
		enc := json.NewEncoder(&buf)
		for _, event := range events {
			enc.Encode(event)
		}
		c.WriteMessage(websocket.TextMessage, []byte(buf.String()))
		c.WriteControl(websocket.CloseMessage, websocket.FormatCloseMessage(websocket.CloseNormalClosure, "synthetic snapshot"), time.Now().Add(time.Second))
	})
	log.Fatal(http.ListenAndServe(":"+port, mux))
}
func main() {
	go serve("8080", "warp4", "TP819-P059-WARP4", []string{"meters", "iso15118", "phase_switch"}, []any{
		evt("evse/state", map[string]any{"iec61851_state": 2}), evt("evse/external_current", map[string]any{"current": 6000}), evt("evse/user_current", map[string]any{"current": 0}),
		evt("meters/0/value_ids", []int{209, 74, 13, 1, 17}), evt("meters/0/values", []any{3.5, -125, 0, 230, nil}),
		evt("ev/state", map[string]any{"soc": 0}), evt("power_manager/low_level_state", map[string]any{"is_3phase": true}),
	})
	go serve("8081", "warp2", "TP819-P059-WARP2", []string{"meter", "meter_all_values"}, []any{
		evt("evse/state", map[string]any{"iec61851_state": 1}), evt("evse/external_current", map[string]any{"current": 7000}),
		evt("meter/values", map[string]any{"power": 320, "energy_abs": 12.5, "energy_rel": 0}), evt("meter/all_values", []any{232, 233, 234, 0, 4, 5}),
		evt("power_manager/low_level_state", map[string]any{"is_3phase": true}),
	})
	serve("8082", "wem", "TP819-P059-WEM", []string{}, []any{
		evt("evse/state", map[string]any{"iec61851_state": 99}), evt("meter/values", map[string]any{"power": 9999}),
		evt("power_manager/state", map[string]any{"external_control": 1}), evt("power_manager/low_level_state", map[string]any{"is_3phase": false}),
	})
}
