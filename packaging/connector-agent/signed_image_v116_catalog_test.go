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

const tuyaV116Release = "plugin-connectors-v1.0.16"
const v116TuyaSource = "22c4b38657bfc8d9ef059c115d02aad239cf8798"
const v116InstallerRevision = "7b46b34c86c944c19f4fdcc2048d528e638997f1"

func verifyV116TuyaAddition(t *testing.T, root, path, store, version string, raw []byte) {
	t.Helper()
	if version != "1.6.12" {
		t.Fatal("unexpected v116 version")
	}
	prior := filepath.Join(root, "packaging/tuya-v116-production", filepath.Base(path))
	src, err := NewCatalogSource(prior, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	entries, err := src.Entries()
	if err != nil || len(entries) != 98 {
		t.Fatal("invalid v115 baseline", err)
	}
	b, err := os.ReadFile(prior)
	if err != nil {
		t.Fatal(err)
	}
	verifyV115DaliReplacement(t, root, prior, store, "1.6.11", b)
	var old, next map[string]any
	if json.Unmarshal(b, &old) != nil || json.Unmarshal(raw, &next) != nil {
		t.Fatal("invalid v116 JSON")
	}
	if next["release_tag"] != tuyaV116Release || next["version"] != version || next["published_at"].(float64) <= old["published_at"].(float64) {
		t.Fatal("invalid v116 envelope")
	}
	prev, now := old["plugins"].([]any), next["plugins"].([]any)
	if len(prev) != 98 || len(now) != 99 || !reflect.DeepEqual(prev, now[:98]) {
		t.Fatal("v116 changed prior entries")
	}
	for _, k := range []string{"plugins", "version", "release_tag", "published_at"} {
		delete(old, k)
		delete(next, k)
	}
	if !reflect.DeepEqual(old, next) {
		t.Fatal("v116 changed agent/expiry/envelope")
	}
	var lock struct {
		Candidate struct {
			SourceCommit string                   `json:"source_commit"`
			Images       map[string]tp819ImagePin `json:"images"`
		} `json:"candidate"`
	}
	lockBytes, err := os.ReadFile(filepath.Join(root, "packaging/tuya-v116-lock.json"))
	if err != nil || json.Unmarshal(lockBytes, &lock) != nil || lock.Candidate.SourceCommit != v116TuyaSource || len(lock.Candidate.Images) != 2 {
		t.Fatal("invalid v116 candidate lock")
	}
	pin, ok := lock.Candidate.Images[runtime.GOARCH]
	if !ok {
		t.Fatal("missing v116 arch")
	}
	templateBytes, err := os.ReadFile(filepath.Join(root, "packaging/tuya-v116-production/catalog-template.json"))
	var want map[string]any
	if err != nil || json.Unmarshal(templateBytes, &want) != nil || want["id"] != "tuya-local" || want["version"] != "0.1.0" {
		t.Fatal("invalid v116 template")
	}
	want["source_commit"] = v116TuyaSource
	want["installer_commit"] = v116InstallerRevision
	want["image_platform"] = "linux/" + runtime.GOARCH
	want["image_id"] = pin.ImageID
	if store == "-containerd" {
		want["image_id"] = pin.ManifestID
	}
	want["image_archive_sha256"] = pin.ArchiveSHA
	want["image_archive_size"] = float64(pin.ArchiveSize)
	if !reflect.DeepEqual(now[98], want) {
		t.Fatal("v116 must append only reviewed Tuya entry")
	}
}

func verifyV116TuyaProfile(t *testing.T, b ProfileBuilder, e CatalogEntry) {
	t.Helper()
	values := map[string]string{
		"TUYA_OWNER_HOST": "192.0.2.1", "TUYA_OWNER_PRODUCT_ID": "fixture-product-001", "TUYA_OWNER_MODEL": "fixture-model", "TUYA_OWNER_FIRMWARE": "fixture-firmware", "TUYA_OWNER_PROFILE": "metering-socket-20240621-dp1-18-19-20-v35", "TUYA_OWNER_MODE": "owner-self-hosted", "TUYA_OWNER_TENANT_ID": "fixture-tenant", "TUYA_ALLOWED_CIDRS": "192.0.2.1/32",
	}
	secrets := map[string]string{"TUYA_OWNER_DEVICE_ID_SECRET": "fixture-device-001", "TUYA_OWNER_LOCAL_KEY_SECRET": "fixtureKey123456", "TUYA_OWNER_REFERENCE_SECRET": strings.Repeat("a", 64)}
	if _, err := b.Build(e, e.ID, 1, nil, "test-only-unusable"); err == nil {
		t.Fatal("missing v116 owner config accepted")
	}
	if len(e.EnvUser) != len(values)+len(secrets) {
		t.Fatal("v116 owner fields changed")
	}
	for k := range values {
		x, ok := e.EnvUser[k]
		if !ok || !x.Required || x.Secret || x.Default != "" {
			t.Fatal("v116 explicit owner field", k)
		}
	}
	for k, v := range secrets {
		x, ok := e.EnvUser[k]
		if !ok || !x.Required || !x.Secret || x.Default != "" {
			t.Fatal("v116 secret field", k)
		}
		if err := b.Secrets.Put(e.ID, "config/"+k, v); err != nil {
			t.Fatal(err)
		}
	}
	p, err := b.Build(e, e.ID, 1, values, "test-only-unusable")
	if err != nil || e.Public().DisplayName != "Tuya 本地计量插座" || p.ImageID != e.ImageID || p.Entrypoint != "/app" || !p.ReviewedImageMetadata || !slices.Contains(p.Env, "SERVICE_SYNC_INTERVAL=10s") {
		t.Fatalf("v116 exact profile mismatch %v", err)
	}
	for k, v := range secrets {
		if !slices.Contains(p.Env, k+"="+secretPrefix+"config/"+k) || slices.Contains(p.Env, k+"="+v) {
			t.Fatal("v116 secret reference drift")
		}
	}
	values["TUYA_OWNER_MODE"] = "commercial"
	if _, err := b.Build(e, e.ID, 1, values, "test-only-unusable"); err == nil {
		t.Fatal("v116 non-owner mode accepted")
	}
	values["TUYA_OWNER_MODE"] = "owner-self-hosted"
	values["TUYA_ALLOWED_CIDRS"] = "192.0.2.1/0"
	if _, err := b.Build(e, e.ID, 1, values, "test-only-unusable"); err == nil {
		t.Fatal("v116 universal CIDR accepted")
	}
}
