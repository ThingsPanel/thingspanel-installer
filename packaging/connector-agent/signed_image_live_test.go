//go:build linux

package agent

import (
	"context"
	"os"
	"os/exec"
	"runtime"
	"strings"
	"testing"
)

func TestPublishedImage(t *testing.T) {
	details, err := exec.Command("docker", "info", "--format", "{{json .DriverStatus}}").Output()
	if err != nil {
		t.Fatal(err)
	}
	suffix := ""
	if strings.Contains(string(details), "io.containerd.snapshotter.v1") {
		suffix = "-containerd"
	}
	src, err := NewCatalogSource(os.Getenv("TP_TEST_CONNECTORS_ROOT")+"/plugins/connectors/catalog-linux-"+runtime.GOARCH+suffix+".json", os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	engine, err := NewUnixDockerEngine("/var/run/docker.sock")
	if err != nil {
		t.Fatal(err)
	}
	for _, id := range []string{"mavlink", "fins", "ocpp", "oms", "dlms"} {
		e, err := src.Entry(id)
		if err != nil {
			t.Fatal(err)
		}
		if _, err = engine.inspectImage(context.Background(), e.ImageID); err == nil {
			t.Fatal("expected missing image")
		}
		if err = engine.ensureSignedImage(context.Background(), e, releaseClient); err != nil {
			t.Fatalf("%s: %v", id, err)
		}
		if err = engine.ensureSignedImage(context.Background(), e, nil); err != nil {
			t.Fatal(err)
		}
		t.Log("fetched and reused", id, runtime.GOARCH, suffix, e.ImageID)
	}
}
