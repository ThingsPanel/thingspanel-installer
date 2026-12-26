//go:build linux

package agent

import (
	"context"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

type hiddenCreate struct {
	*UnixDockerEngine
	hide     bool
	actualID string
}

func (h *hiddenCreate) createContainer(ctx context.Context, name string, r dockerCreateRequest) (string, error) {
	id, err := h.UnixDockerEngine.createContainer(ctx, name, r)
	if err != nil {
		return "", err
	}
	h.actualID = id
	h.hide = true
	return "", context.DeadlineExceeded
}
func (h *hiddenCreate) inspectContainer(ctx context.Context, name string) (dockerContainer, bool, error) {
	if h.hide {
		h.hide = false
		return dockerContainer{}, false, nil
	}
	return h.UnixDockerEngine.inspectContainer(ctx, name)
}
func TestSignedDelayedMAVLink(t *testing.T) {
	ctx := context.Background()
	info, err := exec.Command("docker", "info", "--format", "{{json .DriverStatus}}").Output()
	if err != nil {
		t.Fatal(err)
	}
	suffix := ""
	if strings.Contains(string(info), "io.containerd.snapshotter.v1") {
		suffix = "-containerd"
	}
	src, err := NewCatalogSource(os.Getenv("TP_TEST_CONNECTORS_ROOT")+"/plugins/connectors/catalog-linux-"+runtime.GOARCH+suffix+".json", os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	entry, err := src.Entry("mavlink")
	if err != nil {
		t.Fatal(err)
	}
	store, _ := initialized(t)
	if err = store.AcceptGeneration("mavlink", 1); err != nil {
		t.Fatal(err)
	}
	engine, err := NewUnixDockerEngine("/var/run/docker.sock")
	if err != nil {
		t.Fatal(err)
	}
	h := &hiddenCreate{UnixDockerEngine: engine}
	secrets, err := OpenSecretStore(filepath.Join(t.TempDir(), "secrets.json"))
	if err != nil {
		t.Fatal(err)
	}
	b := ProfileBuilder{Secrets: secrets, Network: "tp_verify_agent_fixture"}
	profile, err := b.Build(entry, "mavlink", 1, nil, "simulated-identity-only")
	if err != nil {
		t.Fatal(err)
	}
	p, err := newDockerPreparer(store, h, []PreparationProfile{profile})
	if err != nil {
		t.Fatal(err)
	}
	p.SetSecrets(secrets)
	a := newActivator(store, p, engine)
	r := PrepareContainerRequest{Instance: "mavlink", Generation: 1, RequestKey: "install-1", Profile: profile.Name}
	obs, err := p.Prepare(ctx, r)
	if err != nil || h.actualID == "" || obs.ErrorCode != "CONTAINER_NOT_OBSERVED_AFTER_INTENT" || obs.ContainerID != "" {
		t.Fatalf("failed to reproduce delayed create: %s %v", obs.ErrorCode, err)
	}
	if _, err = a.Revoke(ctx, "mavlink", 1, "replaced by generation 2"); err != nil {
		t.Fatal(err)
	}
	if err = secrets.DeletePrefix("mavlink", "identity/"); err != nil {
		t.Fatal(err)
	}
	if !errors.Is(store.AcceptGeneration("mavlink", 4), ErrPreparationRecoveryRequired) {
		t.Fatal("store did not protect delayed create")
	}
	s := Service{store: store, activator: a, catalog: src, preparer: p}
	if _, err = s.acceptGeneration(ctx, apiRequest{Instance: "mavlink", Generation: 4}); err != nil {
		t.Fatal(err)
	}
	if !engine.delayedIDAbsent(ctx, h.actualID) {
		t.Fatal("failed to retire old ID")
	}
	p.engine = engine
	profile, err = b.Build(entry, "mavlink", 4, nil, "new-simulated-identity-only")
	if err != nil {
		t.Fatal(err)
	}
	if err = p.SetProfile(profile); err != nil {
		t.Fatal(err)
	}
	r.RequestKey = "install-4"
	r.Generation = 4
	r.Profile = profile.Name
	obs, err = p.Prepare(ctx, r)
	if err != nil || obs.State != PreparationPrepared || obs.ContainerID == h.actualID {
		t.Fatalf("replacement failed %v %s", err, obs.ErrorCode)
	}
	if err = engine.removeContainer(ctx, obs.ContainerID); err != nil {
		t.Fatal(err)
	}
	t.Log("Recovered late MAVLink create after revocation and credential clearing", runtime.GOARCH)
}
