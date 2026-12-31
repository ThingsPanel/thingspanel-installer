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

const p014V121Release = "plugin-connectors-v1.0.21"
const v121P014Source = "4d2fbdcc4ad363a0afea6e5fdf79ad53966362fe"
const v121P014Tree = "fd6a05faceff4250bd5b1a748c8e2bbfe4c3d2c2"
const v121InstallerRevision = "d61b270074bdd99d451e8c245a2c80393eb565da"
const v121ReviewLockSHA = "5255265cb8e3ab606a98efed0cc5830dc7b7351f477c9f792a985c6b58b2d44c"
const v121CandidateImage = "ghcr.io/thingspanel/thingspanel-connector-energy-data@sha256:66509dffa314e75823a3eb5fb8c27f5d61c0d9e8ae297f7807e317caafadd53f"

// Public v121 release asset bytes, not generated or signed by this test.
var v121PublicCatalogs = map[string][2]string{
	"catalog-linux-amd64-containerd.json": {"78f6a571777328eb7f93ce66bbd31b214ef19a4cf868902b5d29cfe73edded7a", "2a585dc7f4de2d2a7efd74829376ad7f98e23016637f1699ea2c822700e2982e"},
	"catalog-linux-amd64.json":            {"8f9fd139ec5685871bb8e8423412022ab4fffe85b47437fe844a93661fd5ec37", "4d6bc22c97fe8a899cdca4eafc6a791754025e1e27e313702e1a107fb3f6cb90"},
	"catalog-linux-arm64-containerd.json": {"165bbc11fe8b8c56483eed5720210f2b5da158538292b4514e7c125a9924833d", "848b3f6ebd91f2d4fcbd0c43105d87edcfda51205ad208b7e1e1f264007cd33d"},
	"catalog-linux-arm64.json":            {"106318e1021630a965ce8bb478a652917e7229d15027e06fc72a788b82d3e3fe", "540fe592d909399e1bc9747126a73f3e1a1a8692878f546fcc5450933736c299"},
}

func v121SHA(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

func verifyV121P014Replacement(t *testing.T, root, path, store, version string, raw []byte) {
	t.Helper()
	if version != "1.6.17" {
		t.Fatal("unexpected v121 version")
	}
	name := filepath.Base(path)
	public, ok := v121PublicCatalogs[name]
	sig, err := os.ReadFile(path + ".sig")
	if !ok || err != nil || v121SHA(raw) != public[0] || v121SHA(sig) != public[1] {
		t.Fatal("v121 public signed catalog bytes drift")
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
	lb, err := os.ReadFile(filepath.Join(root, "packaging/p014-v121-lock.json"))
	if err != nil || v121SHA(lb) != v121ReviewLockSHA || json.Unmarshal(lb, &lock) != nil ||
		lock.Schema != "tp819-p014-v121-reviewed-single-replacement-v1" || lock.Tag != p014V121Release || lock.CatalogVersion != version || lock.OnlyReplacementID != "energy-data" || lock.RetainedEntries != 99 || lock.ResultEntries != 100 ||
		lock.Candidate.ID != "energy-data" || lock.Candidate.Version != "1.0.4" || lock.Candidate.SourceCommit != v121P014Source || lock.Candidate.SourceTree != v121P014Tree || lock.Candidate.PublicIndex != v121CandidateImage || len(lock.Candidate.Images) != 2 || len(lock.BaselineCatalogs) != 4 {
		t.Fatal("v121 exact reviewed lock drift")
	}
	baseline, ok := lock.BaselineCatalogs[name]
	if !ok {
		t.Fatal("missing exact v120 baseline pin")
	}
	prior := filepath.Join(root, "tools/testdata/tp819-v120/plugins/connectors", name)
	b, err := os.ReadFile(prior)
	ps, serr := os.ReadFile(prior + ".sig")
	if err != nil || serr != nil || v121SHA(b) != baseline.CatalogSHA || v121SHA(ps) != baseline.SignatureSHA {
		t.Fatal("v120 historical signed bytes drift")
	}
	oldSource, err := NewCatalogSource(prior, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	oldEntries, err := oldSource.Entries()
	if err != nil || len(oldEntries) != 100 {
		t.Fatal("v120 historical runtime loader rejected", err)
	}
	newSource, err := NewCatalogSource(path, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	newEntries, err := newSource.Entries()
	if err != nil || len(newEntries) != 100 {
		t.Fatal("v121 runtime loader rejected", err)
	}
	verifyV120P014Replacement(t, root, prior, store, "1.6.16", b)

	var old, next map[string]any
	if json.Unmarshal(b, &old) != nil || json.Unmarshal(raw, &next) != nil {
		t.Fatal("v121 JSON invalid")
	}
	if old["release_tag"] != p014V120Release || old["version"] != "1.6.16" || next["release_tag"] != p014V121Release || next["version"] != version || next["published_at"].(float64) <= old["published_at"].(float64) {
		t.Fatal("v121 envelope drift")
	}
	prev, now := old["plugins"].([]any), next["plugins"].([]any)
	if len(prev) != 100 || len(now) != 100 {
		t.Fatal("v121 exact 100 profiles")
	}
	for _, k := range []string{"plugins", "version", "release_tag", "published_at"} {
		delete(old, k)
		delete(next, k)
	}
	if !reflect.DeepEqual(old, next) {
		t.Fatal("v121 changed old agent/expiry/envelope")
	}
	pin, ok := lock.Candidate.Images[runtime.GOARCH]
	if !ok {
		t.Fatal("v121 arch absent")
	}
	wantImage := pin.ImageID
	if store == "-containerd" {
		wantImage = pin.ManifestID
	}
	seen := 0
	for i, p := range prev {
		entry, ok := p.(map[string]any)
		if !ok {
			t.Fatal("invalid v120 entry")
		}
		if entry["id"] != "energy-data" {
			if !reflect.DeepEqual(entry, now[i]) {
				t.Fatal("v121 changed retained profile", entry["id"])
			}
			continue
		}
		seen++
		if !reflect.DeepEqual(entry, baseline.P014) || entry["version"] != "1.0.3" {
			t.Fatal("old P014 exact lock mismatch")
		}
		want := map[string]any{}
		for k, v := range entry {
			want[k] = v
		}
		want["version"] = "1.0.4"
		want["source_commit"] = v121P014Source
		want["installer_commit"] = v121InstallerRevision
		want["image_id"] = wantImage
		want["image_archive_sha256"] = pin.ArchiveSHA
		want["image_archive_size"] = float64(pin.ArchiveSize)
		if !reflect.DeepEqual(now[i], want) {
			t.Fatal("v121 P014 replacement differs from exact reviewed archive/source/profile contract")
		}
	}
	if seen != 1 {
		t.Fatal("v121 must replace exactly P014")
	}
}
