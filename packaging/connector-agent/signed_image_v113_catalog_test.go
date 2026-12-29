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

const modbusV113Release = "plugin-connectors-v1.0.13"
const v113SignerRevision = "037dc1d01694783576a6572280736a0bc8cf1de0"
const v113ModbusSource = "105d44d8ff61e77c9dac24293d8685eef4713d48"

func verifyV113SignedReplacement(t *testing.T, root, path, store, version string, raw []byte) {
	t.Helper()
	if version != "1.6.9" {
		t.Fatal("unexpected v113 catalog version")
	}
	priorPath := filepath.Join(root, "tools/testdata/tp819-v112/plugins/connectors", filepath.Base(path))
	src, err := NewCatalogSource(priorPath, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	entries, err := src.Entries()
	if err != nil || len(entries) != 97 {
		t.Fatalf("historical v112 signed entries %d %v", len(entries), err)
	}
	priorRaw, err := os.ReadFile(priorPath)
	if err != nil {
		t.Fatal(err)
	}
	// Check the complete public catalog envelope and every entry; only the
	// six reviewed Modbus identity fields plus release time/tag/version differ.
	var before, after map[string]any
	if json.Unmarshal(priorRaw, &before) != nil || json.Unmarshal(raw, &after) != nil {
		t.Fatal("invalid v113 catalog envelope")
	}
	if before["release_tag"] != additiveV112Release || before["version"] != "1.6.8" || after["release_tag"] != modbusV113Release || after["version"] != version {
		t.Fatal("wrong v113 predecessor/release")
	}
	bstamp, bok := before["published_at"].(float64)
	astamp, aok := after["published_at"].(float64)
	if !bok || !aok || astamp <= bstamp {
		t.Fatal("v113 publication timestamp not advanced")
	}
	prev, ok := before["plugins"].([]any)
	next, ok2 := after["plugins"].([]any)
	if !ok || !ok2 || len(prev) != 97 || len(next) != 97 {
		t.Fatal("v113 exact 97 entries")
	}
	for _, k := range []string{"plugins", "release_tag", "version", "published_at"} {
		delete(before, k)
		delete(after, k)
	}
	if !reflect.DeepEqual(before, after) {
		t.Fatal("v113 unexpected envelope change")
	}
	pins := map[string]tp819ImagePin{
		"amd64": {ImageID: "sha256:8dca311079cbb0ac7f51e7aef2f847ff6cfc3f45612f2f5a282dfc99705da5ad", ManifestID: "sha256:3002e37423cd894895bc1704c340dd9fb5d217f5d7f571d92d8bd11f9e31d918", ArchiveSHA: "12cef946564d5522f623a2fa3204dd44750a4f8d811c1585719f7e8a01aec7bc", ArchiveSize: 22050816},
		"arm64": {ImageID: "sha256:0f81049bb9e871c01597f16008f0563955fad891d806058a95651b51190ad1d0", ManifestID: "sha256:37c32d875e43312a2b1b70e5ab47667aa4dba6963aacbbb0e4fb14f6b492b182", ArchiveSHA: "c7aeac8aacaaffab87dff9e2aa6a5a2dfcb6c84d98c55236d998642a7b52b1cb", ArchiveSize: 21569024},
	}
	im, ok := pins[runtime.GOARCH]
	if !ok {
		t.Fatal("unexpected v113 test architecture")
	}
	wantImage := im.ImageID
	if store == "-containerd" {
		wantImage = im.ManifestID
	}
	count := 0
	for i, p := range prev {
		old, ok := p.(map[string]any)
		got, ok2 := next[i].(map[string]any)
		if !ok || !ok2 || old["id"] != got["id"] {
			t.Fatalf("v113 entry order changed %d", i)
		}
		if old["id"] != "modbus" {
			if !reflect.DeepEqual(old, got) {
				t.Fatalf("v113 previous entry changed %d", i)
			}
			continue
		}
		count++
		if old["version"] != "1.0.2" || old["source_commit"] != "bc604b09f31aaeb49a4fe587094c11886f64614b" || got["version"] != "1.0.4" || got["source_commit"] != v113ModbusSource || got["installer_commit"] != v113SignerRevision || got["image_id"] != wantImage || got["image_archive_sha256"] != im.ArchiveSHA || got["image_archive_size"] != float64(im.ArchiveSize) {
			t.Fatal("v113 exact reviewed Modbus pins changed")
		}
		for _, k := range []string{"version", "source_commit", "installer_commit", "image_id", "image_archive_sha256", "image_archive_size"} {
			delete(old, k)
			delete(got, k)
		}
		if !reflect.DeepEqual(old, got) {
			t.Fatal("v113 Modbus changed outside approved identity fields")
		}
	}
	if count != 1 {
		t.Fatal("v113 exact single Modbus replacement")
	}
}
