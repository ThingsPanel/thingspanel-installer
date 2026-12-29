//go:build linux

package agent

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"testing"
)

const daliV115Release = "plugin-connectors-v1.0.15"

func verifyV115DaliReplacement(t *testing.T, root, path, store, version string, raw []byte) {
	t.Helper()
	if version != "1.6.11" {
		t.Fatal("wrong DALI catalog version")
	}
	prior := filepath.Join(root, "packaging/dali2-v115", filepath.Base(path))
	src, err := NewCatalogSource(prior, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	entries, err := src.Entries()
	if err != nil || len(entries) != 98 {
		t.Fatal("invalid signed v114 baseline", err)
	}
	b, err := os.ReadFile(prior)
	if err != nil {
		t.Fatal(err)
	}
	verifyV114SignedBatch(t, root, prior, store, "1.6.10", b)
	var before, after map[string]any
	if json.Unmarshal(b, &before) != nil || json.Unmarshal(raw, &after) != nil {
		t.Fatal("bad catalog JSON")
	}
	if after["release_tag"] != daliV115Release || after["version"] != version || after["published_at"].(float64) <= before["published_at"].(float64) {
		t.Fatal("unexpected DALI envelope")
	}
	prev, next := before["plugins"].([]any), after["plugins"].([]any)
	if len(prev) != 98 || len(next) != 98 {
		t.Fatal("wrong exact98 count")
	}
	for _, k := range []string{"plugins", "version", "release_tag", "published_at"} {
		delete(before, k)
		delete(after, k)
	}
	if !reflect.DeepEqual(before, after) {
		t.Fatal("Agent/expiry/envelope drift")
	}
	pins := map[string]tp819ImagePin{
		"amd64": {ImageID: "sha256:b85478d559594b08010e69ab4eb67ec92106ad0ab4e7cc979bfce53c7d7b683c", ManifestID: "sha256:284990613dc258a59084a95aa13d3a22f93cc1f53ef05f1e2648719323d937ea", ArchiveSHA: "1c5edded849c308f974c81e072d7e2e8564a8f829e99b4ed9ccd535c3c703c8e", ArchiveSize: 3287040},
		"arm64": {ImageID: "sha256:1ae958a56c0fa937c467fbe6959c190d7815d506001a92ba0757f9960fd1a592", ManifestID: "sha256:fa5674a6a723260b8cffa11e99c5263d9af21c70f0a6f72a32486533203b7bdd", ArchiveSHA: "8b0ea3fd61640aba949e4b8d1a4a0cd5b23ac92ae287d620ab41fb10b5e380b3", ArchiveSize: 3000320}}
	pin := pins[runtime.GOARCH]
	image := pin.ImageID
	if store == "-containerd" {
		image = pin.ManifestID
	}
	changed := 0
	for i, v := range prev {
		a, b := v.(map[string]any), next[i].(map[string]any)
		if a["id"] != "dali2" {
			if !reflect.DeepEqual(a, b) {
				t.Fatal("other entry changed", a["id"])
			}
			continue
		}
		changed++
		if b["id"] != "dali2" || b["version"] != "1.1.0" || b["source_commit"] != "5ee1e89a75ae822bfa475956a005818464eb5ce7" || b["installer_commit"] != "18fa2778ebb1137bb839904a8566fcf566e0d480" || b["image_id"] != image || b["image_archive_sha256"] != pin.ArchiveSHA || b["image_archive_size"] != float64(pin.ArchiveSize) {
			t.Fatal("DALI candidate pin drift")
		}
		for _, k := range []string{"env", "args", "identity", "health", "entrypoint", "kind", "image_platform", "delivery"} {
			if !reflect.DeepEqual(a[k], b[k]) {
				t.Fatal("DALI installation contract drift", k)
			}
		}
	}
	if changed != 1 {
		t.Fatal("DALI replacement missing")
	}
}
