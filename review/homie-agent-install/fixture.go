package main

import (
	mqtt "github.com/eclipse/paho.mqtt.golang"
	broker "github.com/mochi-mqtt/server/v2"
	"github.com/mochi-mqtt/server/v2/hooks/auth"
	"github.com/mochi-mqtt/server/v2/listeners"
	"log"
	"os"
	"time"
)

func main() {
	// Ephemeral internal test broker: never exposed to the host or internet.
	b := broker.New(nil)
	if err := b.AddHook(new(auth.AllowHook), nil); err != nil {
		log.Fatal(err)
	}
	if err := b.AddListener(listeners.NewTCP(listeners.Config{ID: "homie-lab", Address: "0.0.0.0:1883"})); err != nil {
		log.Fatal(err)
	}
	if err := b.Serve(); err != nil {
		log.Fatal(err)
	}
	defer b.Close()
	p := mqtt.NewClient(mqtt.NewClientOptions().AddBroker("tcp://127.0.0.1:1883").SetClientID("homie-synthetic-publisher"))
	t := p.Connect()
	if !t.WaitTimeout(3*time.Second) || t.Error() != nil {
		log.Fatal("fixture connect failed")
	}
	defer p.Disconnect(0)
	send := func(topic, payload string, retain bool) {
		t := p.Publish(topic, 1, retain, payload)
		if !t.WaitTimeout(3*time.Second) || t.Error() != nil {
			log.Fatal("fixture send failed")
		}
	}
	// Homie 4.0 retained state snapshot and non-retained wrong topic.
	state := "ready"
	if len(os.Args) > 1 && os.Args[1] == "lost" {
		state = "lost"
	}
	send("homie/lamp/$homie", "4.0.0", true)
	send("homie/lamp/room/temp/$datatype", "float", true)
	send("homie/lamp/room/active/$datatype", "boolean", true)
	send("homie/lamp/room/temp", "0", true)
	send("homie/lamp/room/active", "false", true)
	send("homie/lamp/$state", state, true)
	tick := time.NewTicker(400 * time.Millisecond)
	defer tick.Stop()
	for range tick.C {
		send("other/lamp/room/temp", "99", false)
	}
}
