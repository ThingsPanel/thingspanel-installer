//go:build linux

package agent

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"slices"
	"strings"
	"testing"
)

const nexblueV117Release = "plugin-connectors-v1.0.17"
const v117NexblueSource = "61c7906cd9604da32d4e8b18fbd48b6341976e91"
const v117InstallerRevision = "00befdbb85dbda98d061d66bd31707da8312c51b"

func verifyV117NexblueAddition(t *testing.T, root, path, store, version string, raw []byte) {
	t.Helper()
	if version != "1.6.13" {
		t.Fatal("unexpected v117 version")
	}
	prior := filepath.Join(root, "packaging/nexblue-production", filepath.Base(path))
	src, err := NewCatalogSource(prior, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	entries, err := src.Entries()
	if err != nil || len(entries) != 99 {
		t.Fatal("invalid v116 baseline", err)
	}
	b, err := os.ReadFile(prior)
	if err != nil {
		t.Fatal(err)
	}
	verifyV116TuyaAddition(t, root, prior, store, "1.6.12", b)
	var old, next map[string]any
	if json.Unmarshal(b, &old) != nil || json.Unmarshal(raw, &next) != nil {
		t.Fatal("invalid v117 JSON")
	}
	if next["release_tag"] != nexblueV117Release || next["version"] != version || next["published_at"].(float64) <= old["published_at"].(float64) {
		t.Fatal("invalid v117 envelope")
	}
	prev, now := old["plugins"].([]any), next["plugins"].([]any)
	if len(prev) != 99 || len(now) != 100 || !reflect.DeepEqual(prev, now[:99]) {
		t.Fatal("v117 changed prior entries")
	}
	for _, k := range []string{"plugins", "version", "release_tag", "published_at"} {
		delete(old, k)
		delete(next, k)
	}
	if !reflect.DeepEqual(old, next) {
		t.Fatal("v117 changed agent/expiry/envelope")
	}
	var lock struct {
		Candidate struct {
			SourceCommit string                   `json:"source_commit"`
			Images       map[string]tp819ImagePin `json:"images"`
		} `json:"candidate"`
	}
	lockBytes, err := os.ReadFile(filepath.Join(root, "packaging/nexblue-lock.json"))
	if err != nil || json.Unmarshal(lockBytes, &lock) != nil || lock.Candidate.SourceCommit != v117NexblueSource || len(lock.Candidate.Images) != 2 {
		t.Fatal("invalid v117 candidate lock")
	}
	pin, ok := lock.Candidate.Images[runtime.GOARCH]
	if !ok {
		t.Fatal("missing v117 arch")
	}
	templateBytes, err := os.ReadFile(filepath.Join(root, "packaging/nexblue-production/catalog-template.json"))
	var want map[string]any
	if err != nil || json.Unmarshal(templateBytes, &want) != nil || want["id"] != "nexblue-cloud" || want["version"] != "0.1.0" {
		t.Fatal("invalid v117 template")
	}
	want["source_commit"] = v117NexblueSource
	want["installer_commit"] = v117InstallerRevision
	want["image_platform"] = "linux/" + runtime.GOARCH
	want["image_id"] = pin.ImageID
	if store == "-containerd" {
		want["image_id"] = pin.ManifestID
	}
	want["image_archive_sha256"] = pin.ArchiveSHA
	want["image_archive_size"] = float64(pin.ArchiveSize)
	if !reflect.DeepEqual(now[99], want) {
		t.Fatal("v117 must append only reviewed NexBlue entry")
	}
}

func verifyV117NexblueProfile(t *testing.T, b ProfileBuilder, e CatalogEntry) {
	t.Helper()
	values := map[string]string{"NEXBLUE_OWNER_TENANT_ID": "fixture-tenant", "NEXBLUE_SELF_USE_CONFIRMED": "true"}
	secrets := map[string]string{"NEXBLUE_OWNER_USERNAME_SECRET": "fixture@example.invalid", "NEXBLUE_OWNER_PASSWORD": "fixture-password", "NEXBLUE_OWNER_SERIAL_SECRET": "fixture-serial", "NEXBLUE_OWNER_REFERENCE_SECRET": strings.Repeat("a", 64)}
	if _, err := b.Build(e, e.ID, 1, nil, "test-only-unusable"); err == nil {
		t.Fatal("missing v117 owner config accepted")
	}
	if len(e.EnvUser) != len(values)+len(secrets) {
		t.Fatal("v117 owner fields changed")
	}
	for k := range values {
		x, ok := e.EnvUser[k]
		if !ok || !x.Required || x.Secret || x.Default != "" {
			t.Fatal("v117 explicit owner field", k)
		}
	}
	for k, v := range secrets {
		x, ok := e.EnvUser[k]
		if !ok || !x.Required || !x.Secret || x.Default != "" {
			t.Fatal("v117 secret field", k)
		}
		if err := b.Secrets.Put(e.ID, "config/"+k, v); err != nil {
			t.Fatal(err)
		}
	}
	p, err := b.Build(e, e.ID, 1, values, "test-only-unusable")
	if err != nil || e.Public().DisplayName != "NexBlue Edge 2 自有设备监测" || p.ImageID != e.ImageID || p.Entrypoint != "/app" || !p.ReviewedImageMetadata || !slices.Contains(p.Env, "SERVICE_SYNC_INTERVAL=10s") {
		t.Fatalf("v117 exact profile mismatch %v", err)
	}
	for k, v := range secrets {
		if !slices.Contains(p.Env, k+"="+secretPrefix+"config/"+k) || slices.Contains(p.Env, k+"="+v) {
			t.Fatal("v117 secret reference drift")
		}
	}
	values["NEXBLUE_SELF_USE_CONFIRMED"] = "false"
	if _, err := b.Build(e, e.ID, 1, values, "test-only-unusable"); err == nil {
		t.Fatal("v117 missing personal consent accepted")
	}
}
