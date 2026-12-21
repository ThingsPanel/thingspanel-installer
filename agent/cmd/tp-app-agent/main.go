//go:build linux || darwin

// tp-app-agent serves only the optional application endpoint on a dedicated private socket.
package main

import (
	"flag"
	"log"
	"net/http"
	"time"

	"thingspanel-installer-agent-state/internal/control"
)

func main() {
	socket := flag.String("socket", "", "private Unix socket")
	file := flag.String("token-file", "", "private token file")
	flag.Parse()
	token, err := control.ReadToken(*file)
	if err != nil {
		log.Fatal(err)
	}
	mux := http.NewServeMux()
	if *socket == "" || !control.RegisterNodeRed(mux, []byte(token)) {
		log.Fatal("missing socket, absolute TP_NODE_RED_MANAGER or NR_INSTANCE_ID")
	}
	listener, err := control.ListenPrivate(*socket)
	if err != nil {
		log.Fatal(err)
	}
	server := http.Server{Handler: mux, ReadTimeout: 10 * time.Second}
	log.Fatal(server.Serve(listener))
}
