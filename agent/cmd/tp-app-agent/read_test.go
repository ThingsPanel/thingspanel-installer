//go:build linux || darwin

package main

import "testing"

func TestReadAssignedEditor(t *testing.T) {
	var e editor
	e.Config.Labels = map[string]string{"com.docker.compose.project": "tp-nr", "com.docker.compose.service": "editor", "io.thingspanel.integration.version": "0.1.4"}
	e.Config.Env = []string{"NR_INSTANCE_ID=other"}
	if _, ok := e.read("tp-nr", "status"); ok {
		t.Fatal("mismatched instance")
	}
	e.Config.Env = []string{"NR_INSTANCE_ID=tp-nr"}
	if got, ok := e.read("tp-nr", "version"); !ok || got != "0.1.4" {
		t.Fatal("version")
	}
	for _, tc := range []struct {
		running              bool
		status, health, want string
	}{
		{true, "running", "healthy", "enabled"}, {true, "running", "starting", "failed"}, {true, "running", "unhealthy", "failed"}, {false, "exited", "healthy", "disabled"}, {false, "dead", "", "failed"},
	} {
		e.State.Running, e.State.Status, e.State.Health.Status = tc.running, tc.status, tc.health
		if got, ok := e.read("tp-nr", "status"); !ok || got != tc.want {
			t.Errorf("%+v got %s", tc, got)
		}
	}
}
