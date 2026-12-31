//go:build linux

package agent

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"testing"
)

const p014V120Release = "plugin-connectors-v1.0.20"
const v120P014Source = "197e2129a85c1a335c4b3f497a27244093461b5a"
const v120P014Tree = "aa98cb82f7e06b1d4cad9af9905e0e153b4be5eb"
const v120InstallerRevision = "ed07e6f5d0ea10fbb190d4f1a69be7d9bfd949e2"
const v120ReviewLockSHA = "861af426609e21ccdd9805f2c0773f3b4f05a63b84abc6c80f3c7f24781214d8"
const v120CandidateImage = "ghcr.io/thingspanel/thingspanel-connector-energy-data@sha256:01276571aed57346059321d95cacbd3ccf9c6b207e7474cfc1bbed2610a41563"

// Public v120 release asset bytes, not generated or signed by this test.
var v120PublicCatalogs = map[string][2]string{
	"catalog-linux-amd64-containerd.json": {"9358e8e06f0675f96a6ea0816df3e0303dd9a1980aa283d829f54b6854e04742", "0f3d97348e9658470acf74579a9dc8208340f4a3b94be37dd6b41eff798d5758"},
	"catalog-linux-amd64.json":            {"5d18a2cb16ed8c0fbf5de51d8f6dddf6989d15032f543d77d2fa137b6cca04a0", "e6a6f9ca3aae4c73c86ec15077c996dcffa02da3c7581801474dd063f198bbcc"},
	"catalog-linux-arm64-containerd.json": {"b331107c6a5a14f5e54a3aed2b5dc12fce9be00c979269fdfc30cb77f448964c", "981d46f3a83f7e5a8676b3bcca0a75e923688f8306d29746b4f9f86aae4b845d"},
	"catalog-linux-arm64.json":            {"63d7306f8ba6ed1e7af45a6f8f8f60b8efcf07efecbe14b9964a3e12dbd5459f", "36077bd1f51d7ca01a5e22d0c54c0943b6611b846797e5975880ae7cb4e35a0c"},
}

func v120SHA(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

func verifyV120P014Replacement(t *testing.T, root, path, store, version string, raw []byte) {
	t.Helper()
	if version != "1.6.16" {
		t.Fatal("unexpected v120 version")
	}
	name := filepath.Base(path)
	public, ok := v120PublicCatalogs[name]
	sig, err := os.ReadFile(path + ".sig")
	if !ok || err != nil || v120SHA(raw) != public[0] || v120SHA(sig) != public[1] {
		t.Fatal("v120 public signed catalog bytes drift")
	}
	var lock struct {
		Schema            string `json:"schema"`
		Tag               string `json:"tag"`
		CatalogVersion    string `json:"catalog_version"`
		OnlyReplacementID string `json:"only_replacement_id"`
		RetainedEntries   int    `json:"retained_entries"`
		ResultEntries     int    `json:"result_entries"`
		Candidate         struct {
			ID           string                   `json:"id"`
			Version      string                   `json:"version"`
			SourceCommit string                   `json:"source_commit"`
			SourceTree   string                   `json:"source_tree"`
			PublicIndex  string                   `json:"public_index"`
			Images       map[string]tp819ImagePin `json:"images"`
		} `json:"candidate"`
		BaselineCatalogs map[string]struct {
			CatalogSHA   string         `json:"catalog_sha256"`
			SignatureSHA string         `json:"signature_sha256"`
			P014         map[string]any `json:"p014"`
		} `json:"baseline_catalogs"`
	}
	lb, err := os.ReadFile(filepath.Join(root, "packaging/p014-v120-lock.json"))
	if err != nil || v120SHA(lb) != v120ReviewLockSHA || json.Unmarshal(lb, &lock) != nil ||
		lock.Schema != "tp819-p014-v120-reviewed-single-replacement-v1" || lock.Tag != p014V120Release || lock.CatalogVersion != version || lock.OnlyReplacementID != "energy-data" || lock.RetainedEntries != 99 || lock.ResultEntries != 100 ||
		lock.Candidate.ID != "energy-data" || lock.Candidate.Version != "1.0.3" || lock.Candidate.SourceCommit != v120P014Source || lock.Candidate.SourceTree != v120P014Tree || lock.Candidate.PublicIndex != v120CandidateImage || len(lock.Candidate.Images) != 2 || len(lock.BaselineCatalogs) != 4 {
		t.Fatal("v120 exact reviewed lock drift")
	}
	baseline, ok := lock.BaselineCatalogs[name]
	if !ok {
		t.Fatal("missing exact v117 baseline pin")
	}
	prior := filepath.Join(root, "tools/testdata/tp819-v117/plugins/connectors", name)
	b, err := os.ReadFile(prior)
	ps, serr := os.ReadFile(prior + ".sig")
	if err != nil || serr != nil || v120SHA(b) != baseline.CatalogSHA || v120SHA(ps) != baseline.SignatureSHA {
		t.Fatal("v117 historical signed bytes drift")
	}
	oldSource, err := NewCatalogSource(prior, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	oldEntries, err := oldSource.Entries()
	if err != nil || len(oldEntries) != 100 {
		t.Fatal("v117 historical runtime loader rejected", err)
	}
	newSource, err := NewCatalogSource(path, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	newEntries, err := newSource.Entries()
	if err != nil || len(newEntries) != 100 {
		t.Fatal("v120 runtime loader rejected", err)
	}
	verifyV117NexblueAddition(t, root, prior, store, "1.6.13", b)

	var old, next map[string]any
	if json.Unmarshal(b, &old) != nil || json.Unmarshal(raw, &next) != nil {
		t.Fatal("v120 JSON invalid")
	}
	if old["release_tag"] != nexblueV117Release || old["version"] != "1.6.13" || next["release_tag"] != p014V120Release || next["version"] != version || next["published_at"].(float64) <= old["published_at"].(float64) {
		t.Fatal("v120 envelope drift")
	}
	prev, now := old["plugins"].([]any), next["plugins"].([]any)
	if len(prev) != 100 || len(now) != 100 {
		t.Fatal("v120 exact 100 profiles")
	}
	for _, k := range []string{"plugins", "version", "release_tag", "published_at"} {
		delete(old, k)
		delete(next, k)
	}
	if !reflect.DeepEqual(old, next) {
		t.Fatal("v120 changed old agent/expiry/envelope")
	}
	pin, ok := lock.Candidate.Images[runtime.GOARCH]
	if !ok {
		t.Fatal("v120 arch absent")
	}
	wantImage := pin.ImageID
	if store == "-containerd" {
		wantImage = pin.ManifestID
	}
	seen := 0
	for i, p := range prev {
		entry, ok := p.(map[string]any)
		if !ok {
			t.Fatal("invalid v117 entry")
		}
		if entry["id"] != "energy-data" {
			if !reflect.DeepEqual(entry, now[i]) {
				t.Fatal("v120 changed retained profile", entry["id"])
			}
			continue
		}
		seen++
		if !reflect.DeepEqual(entry, baseline.P014) || entry["version"] != "1.0.2" {
			t.Fatal("old P014 exact lock mismatch")
		}
		want := map[string]any{}
		for k, v := range entry {
			want[k] = v
		}
		want["version"] = "1.0.3"
		want["source_commit"] = v120P014Source
		want["installer_commit"] = v120InstallerRevision
		want["image_id"] = wantImage
		want["image_archive_sha256"] = pin.ArchiveSHA
		want["image_archive_size"] = float64(pin.ArchiveSize)
		if !reflect.DeepEqual(now[i], want) {
			t.Fatal("v120 P014 replacement differs from exact reviewed archive/source/profile contract")
		}
	}
	if seen != 1 {
		t.Fatal("v120 must replace exactly P014")
	}
}
