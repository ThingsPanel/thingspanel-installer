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

const batchV114Release = "plugin-connectors-v1.0.14"
const v114SignerRevision = "984acd73852b80f3bd7b3d4cd9f6c58ad5c6941c"
const v114PleosSource = "e8c0e8c3b74d0ee69fec4229a46a6761126aaca6"
const v114EnergySource = "1ea8c56896980056382088bc0b9166c49cafad01"

func verifyV114SignedBatch(t *testing.T, root, path, store, version string, raw []byte) {
	t.Helper()
	if version != "1.6.10" {
		t.Fatal("wrong v114 version")
	}
	priorPath := filepath.Join(root, "tools/testdata/tp819-v113/plugins/connectors", filepath.Base(path))
	prior, err := NewCatalogSource(priorPath, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	entries, err := prior.Entries()
	if err != nil || len(entries) != 97 {
		t.Fatalf("invalid historical v113 signed entries: %d %v", len(entries), err)
	}
	oldRaw, err := os.ReadFile(priorPath)
	var before, after map[string]any
	if err != nil || json.Unmarshal(oldRaw, &before) != nil || json.Unmarshal(raw, &after) != nil {
		t.Fatal("invalid v114 catalog")
	}
	if before["release_tag"] != modbusV113Release || before["version"] != "1.6.9" || after["release_tag"] != batchV114Release || after["version"] != version {
		t.Fatal("wrong v114 release")
	}
	bt, bok := before["published_at"].(float64)
	at, aok := after["published_at"].(float64)
	if !bok || !aok || at <= bt {
		t.Fatal("v114 timestamp must advance")
	}
	prev, pok := before["plugins"].([]any)
	next, nok := after["plugins"].([]any)
	if !pok || !nok || len(prev) != 97 || len(next) != 98 {
		t.Fatal("wrong exact v114 entry counts")
	}
	for _, k := range []string{"plugins", "version", "release_tag", "published_at"} {
		delete(before, k)
		delete(after, k)
	}
	if !reflect.DeepEqual(before, after) {
		t.Fatal("v114 release envelope changed")
	}
	// Read independently reviewed candidate handoffs, pinned byte-for-byte.
	type handoff struct {
		Template map[string]any `json:"template"`
		Images   map[string]struct {
			ImageID     string `json:"image_id"`
			ManifestID  string `json:"manifest_id"`
			ArchiveSHA  string `json:"image_archive_sha256"`
			ArchiveSize int64  `json:"image_archive_size"`
		} `json:"images"`
		Source string `json:"source_commit"`
	}
	var pleos, energy handoff
	v112ReadExact(t, filepath.Join(root, "packaging/v114-p038-handoff.json"), "1a81aacadcbc2ab116bcee86768d2405ff7643f1f5232eaa8ec09d0b0e7df850", &pleos)
	v112ReadExact(t, filepath.Join(root, "packaging/v114-p014-final-handoff.review-only.json"), "0919d5dfb45edf01f70a717b891ac0d1f834471e799176bc77cd227da6163b4c", &energy)
	if pleos.Source != v114PleosSource || energy.Source != v114EnergySource {
		t.Fatal("v114 source pins")
	}
	for _, p := range []*handoff{&pleos, &energy} {
		im, ok := p.Images[runtime.GOARCH]
		if !ok || len(p.Images) != 2 {
			t.Fatal("missing architecture pin")
		}
		id := im.ImageID
		if store == "-containerd" {
			id = im.ManifestID
		}
		p.Template["image_id"] = id
		p.Template["image_platform"] = "linux/" + runtime.GOARCH
		p.Template["image_archive_sha256"] = im.ArchiveSHA
		p.Template["image_archive_size"] = float64(im.ArchiveSize)
		p.Template["source_commit"] = p.Source
		p.Template["installer_commit"] = v114SignerRevision
	}
	count := 0
	for i, p := range prev {
		old, ok := p.(map[string]any)
		got, ok2 := next[i].(map[string]any)
		if !ok || !ok2 || old["id"] != got["id"] {
			t.Fatal("v114 entry order drift")
		}
		if old["id"] == "energy-data" {
			count++
			if old["version"] != "1.0.1" || old["source_commit"] != "f0f5a779909a7f6e3ea5e6125416bf285737a1f4" || got["version"] != "1.0.2" || !reflect.DeepEqual(got, energy.Template) {
				t.Fatal("P014 exact reviewed replacement mismatch")
			}
			for _, k := range []string{"id", "kind", "delivery", "entrypoint", "args", "env", "env_user", "health", "identity"} {
				if !reflect.DeepEqual(old[k], got[k]) {
					t.Fatalf("P014 runtime changed: %s", k)
				}
			}
		} else if !reflect.DeepEqual(old, got) {
			t.Fatalf("v114 unrelated entry changed %d", i)
		}
	}
	if count != 1 || !reflect.DeepEqual(next[97], pleos.Template) {
		t.Fatal("v114 must replace only P014 and append exact P038")
	}
}

func verifyV114PleosProfile(t *testing.T, b ProfileBuilder, e CatalogEntry) {
	t.Helper()
	if _, err := b.Build(e, e.ID, 1, nil, "test-only-unusable"); err == nil {
		t.Fatal("missing P038 owner config accepted")
	}
	values := map[string]string{"PLEOS_OWNER_BRAND": "hyundai", "PLEOS_OWNER_TENANT_ID": "fixture-tenant", "PLEOS_PRIVATE_PROTOTYPE": "owner-self-hosted"}
	secrets := map[string]string{"PLEOS_OWNER_CLIENT_ID_SECRET": "fixture-id", "PLEOS_OWNER_CLIENT_SECRET": "fixture-secret", "PLEOS_OWNER_VIN_SECRET": "TESTVN12345678901", "PLEOS_OWNER_REFERENCE_SECRET": strings.Repeat("a", 64)}
	if len(e.EnvUser) != len(values)+len(secrets) {
		t.Fatal("P038 owner fields changed")
	}
	for k := range values {
		spec, ok := e.EnvUser[k]
		if !ok || !spec.Required || spec.Secret || spec.Default != "" {
			t.Fatalf("P038 explicit owner field policy %s", k)
		}
	}
	for k, v := range secrets {
		spec, ok := e.EnvUser[k]
		if !ok || !spec.Required || !spec.Secret || spec.Default != "" {
			t.Fatalf("P038 secret field policy %s", k)
		}
		if err := b.Secrets.Put(e.ID, "config/"+k, v); err != nil {
			t.Fatal(err)
		}
	}
	p, err := b.Build(e, e.ID, 1, values, "test-only-unusable")
	if err != nil || e.Public().DisplayName != "Pleos 自有车辆监测" || p.ImageID != e.ImageID || p.Entrypoint != "/app" || !p.ReviewedImageMetadata || !slices.Contains(p.Env, "SERVICE_SYNC_INTERVAL=10s") {
		t.Fatalf("P038 exact owner profile mismatch %v", err)
	}
	for k, v := range secrets {
		if !slices.Contains(p.Env, k+"="+secretPrefix+"config/"+k) || slices.Contains(p.Env, k+"="+v) {
			t.Fatal("P038 secret reference drift")
		}
	}
	values["PLEOS_PRIVATE_PROTOTYPE"] = "commercial"
	if _, err := b.Build(e, e.ID, 1, values, "test-only-unusable"); err == nil {
		t.Fatal("P038 non-owner mode accepted")
	}
}
