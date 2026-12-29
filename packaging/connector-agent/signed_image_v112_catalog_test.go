//go:build linux

package agent

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"slices"
	"testing"
)

const additiveV112Release = "plugin-connectors-v1.0.12"
const v112SignerRevision = "c32e345158782c95eb8b376a9e9e23c24f2bba13"

func isV112Addition(id string) bool { return id == "powerwall-local" || id == "e3dc-rscp-local" }

// Pins from the root-reviewed actual dual-architecture candidate handoffs,
// not from the signed output being checked.
func v112ExpectedCandidates() map[string]tp819Candidate {
	return map[string]tp819Candidate{
		"powerwall-local": {ID: "powerwall-local", Version: "1.0.0", SourceCommit: "9dff33be6d744d6ab78c3ec65fb2dd0852f66c47", Images: map[string]tp819ImagePin{
			"amd64": {ImageID: "sha256:84d4fd9abb14518c0d18d63bc1858b587f447d1db6698cd83aecd302e364e0c5", ManifestID: "sha256:da58b6f2bc2d5dfe23e82ef46da570a51bf93c9fa26cced04f765eaa5dd8b4e3", ArchiveSHA: "7557e00aa912dd5bdd1a907015ec23b5a0095283295ebd26082fe10daa100787", ArchiveSize: 6707200},
			"arm64": {ImageID: "sha256:ec0981ba66b8a2a0e04295d3e7e38845b7bb1a3d418d0417105a4a0c859c65d2", ManifestID: "sha256:30cdf6facb8a36062288a307af9fb8dc7b55895ea8598cbbf9be70a0723c95a3", ArchiveSHA: "6d71fac5c59e6fac24a78e96a875160451d6c6d9f57faa4fbff0d0c1ce51097f", ArchiveSize: 6952960},
		}},
		"e3dc-rscp-local": {ID: "e3dc-rscp-local", Version: "1.0.0", SourceCommit: "b21aec942fcf79e230434d751dc51767570a8187", Images: map[string]tp819ImagePin{
			"amd64": {ImageID: "sha256:25d965dd0da7f95fd562dd21a1fb84624847dc744ad0ec5cc49b6683184a2f2b", ManifestID: "sha256:f5978f2054acda927fcc1b5148b558e3fba1192599505b86fffb290b231d6846", ArchiveSHA: "cd6bd425930a6bc04bd1d974a1e615f57ae1264be1e0e134d495927428520cac", ArchiveSize: 6604800},
			"arm64": {ImageID: "sha256:f684914890ce8dad0fc3b58370d90b3e305f294b72b7f96fb358d0dabe64035e", ManifestID: "sha256:8da3a13727795da0ae04e1da420788ed0712b79de6bc594430f548b385f909d5", ArchiveSHA: "4fca3a89cabab30be1c83624b9a8d089c2a3d53dc39718a5d6bd346f444f056b", ArchiveSize: 6860800},
		}},
	}
}

func v112ReadExact(t *testing.T, path, digest string, result any) {
	t.Helper()
	b, err := os.ReadFile(path)
	if err != nil || fmt.Sprintf("%x", sha256.Sum256(b)) != digest || json.Unmarshal(b, result) != nil {
		t.Fatalf("v112 reviewed JSON bytes changed: %s", filepath.Base(path))
	}
}

func verifyV112SignedAdditions(t *testing.T, root, path, store, version string, raw []byte) {
	t.Helper()
	if version != "1.6.8" {
		t.Fatal("unexpected v112 catalog version")
	}
	// Original production-signed v111 bytes are historical fixtures, not newly
	// constructed test data. All 95 entries must remain equal and ordered.
	oldPath := filepath.Join(root, "tools/testdata/tp819-v111/plugins/connectors", filepath.Base(path))
	oldSrc, err := NewCatalogSource(oldPath, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	oldEntries, err := oldSrc.Entries()
	if err != nil || len(oldEntries) != 95 {
		t.Fatalf("historical v111 signed entries %d %v", len(oldEntries), err)
	}
	var before, after struct {
		ReleaseTag string            `json:"release_tag"`
		Version    string            `json:"version"`
		Plugins    []json.RawMessage `json:"plugins"`
	}
	oldRaw, err := os.ReadFile(oldPath)
	if err != nil || json.Unmarshal(oldRaw, &before) != nil || json.Unmarshal(raw, &after) != nil || before.ReleaseTag != p059V111Release || before.Version != "1.6.7" || after.ReleaseTag != additiveV112Release || len(before.Plugins) != 95 || len(after.Plugins) != 97 {
		t.Fatal("v112 additive envelope changed")
	}
	for i, p := range before.Plugins {
		var a, b any
		if json.Unmarshal(p, &a) != nil || json.Unmarshal(after.Plugins[i], &b) != nil || !reflect.DeepEqual(a, b) {
			t.Fatalf("v112 retained original entry changed %d", i)
		}
	}
	var lock struct {
		Tag             string `json:"tag"`
		Version         string `json:"catalog_version"`
		DraftID         int64  `json:"draft_id"`
		P041            string `json:"prelock_sha256"`
		P011            string `json:"p011_prelock_sha256"`
		CandidateAssets map[string]struct {
			ID    int64  `json:"asset_id"`
			SHA   string `json:"sha256"`
			Size  int64  `json:"size"`
			State string `json:"state"`
		} `json:"candidate_asset_pins"`
	}
	v112ReadExact(t, filepath.Join(root, "packaging/v112-p041-final-draft-lock.json"), "0228af83c8e5783774523772dc5c9835d6b7de0a615eb095ca912d5b38d02a04", &lock)
	if lock.Tag != additiveV112Release || lock.Version != version || lock.DraftID != 501707159 || lock.P041 != "25fd9d0a09ebafb1058e904533b44a84ecbfcec42f41c90890da02efbf8f82d6" || lock.P011 != "711621f7eadfc0eaa18b78ac14c11b32dd5b63b0dec0633a5d42854102f8b31a" || len(lock.CandidateAssets) != 4 {
		t.Fatal("v112 exact reviewed draft lock mismatch")
	}
	pins := v112ExpectedCandidates()
	templateSHA := map[string]string{"powerwall-local": "0e77f36525b48b246a4f8ed69f114e9512c6a0fbbc2ca33d7c2d27a42368b495", "e3dc-rscp-local": "a11756d3c2a8c4fd77a940ecf91298bb8ab70996b7e3fe9210e3c34bcc1ff087"}
	for i, id := range []string{"powerwall-local", "e3dc-rscp-local"} {
		task, preSHA := "p041", lock.P041
		if id == "e3dc-rscp-local" {
			task, preSHA = "p011", lock.P011
		}
		var pre struct {
			Candidate tp819Candidate `json:"candidate"`
		}
		v112ReadExact(t, filepath.Join(root, "packaging/v112-"+task+"-candidate-prelock.json"), preSHA, &pre)
		pin := pins[id]
		if !reflect.DeepEqual(pre.Candidate, pin) {
			t.Fatalf("v112 reviewed candidate changed %s", id)
		}
		for arch, img := range pin.Images {
			a, ok := lock.CandidateAssets[id+"-image-linux-"+arch+".tar"]
			if !ok || a.ID <= 0 || a.SHA != img.ArchiveSHA || a.Size != img.ArchiveSize || a.State != "uploaded" {
				t.Fatalf("v112 asset lock differs %s/%s", id, arch)
			}
		}
		var expected, actual map[string]any
		v112ReadExact(t, filepath.Join(root, "packaging/v112-"+task+"-source-template.exact.json"), templateSHA[id], &expected)
		image := pin.Images[runtime.GOARCH]
		imageID := image.ImageID
		if store == "-containerd" {
			imageID = image.ManifestID
		}
		expected["image_id"] = imageID
		expected["image_platform"] = "linux/" + runtime.GOARCH
		expected["image_archive_sha256"] = image.ArchiveSHA
		expected["image_archive_size"] = float64(image.ArchiveSize)
		expected["source_commit"] = pin.SourceCommit
		expected["installer_commit"] = v112SignerRevision
		if json.Unmarshal(after.Plugins[95+i], &actual) != nil || !reflect.DeepEqual(expected, actual) {
			t.Fatalf("v112 additive exact template/package mismatch %s", id)
		}
	}
}

func v112OperatorValues(t *testing.T, b ProfileBuilder, e CatalogEntry) map[string]string {
	t.Helper()
	if _, err := b.Build(e, e.ID, 1, nil, "test-only-unusable"); err == nil {
		t.Fatalf("missing v112 operator config accepted %s", e.ID)
	}
	key := "RSCP_ALLOWED_CIDRS"
	count := 1
	if e.ID == "powerwall-local" {
		key = "POWERWALL_ALLOWED_CIDRS"
		count = 2
	}
	f, ok := e.EnvUser[key]
	if !ok || len(e.EnvUser) != count || !f.Required || f.Secret || f.Default != "" || f.Pattern != "[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8])(?: *, *[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8]))*" {
		t.Fatalf("v112 explicit CIDR field policy %s", e.ID)
	}
	values := map[string]string{key: "192.0.2.1/32"}
	if e.ID == "powerwall-local" {
		ca, ok := e.EnvUser["POWERWALL_GATEWAY_CA_B64"]
		if !ok || !ca.Required || !ca.Secret || ca.Default != "" || ca.Pattern != "[A-Za-z0-9+/]+={0,2}" {
			t.Fatal("v112 required operator CA secret field")
		}
		if _, err := b.Build(e, e.ID, 1, values, "test-only-unusable"); err == nil {
			t.Fatal("missing v112 required CA accepted")
		}
		// In-memory profile test: placeholder secret reference, not a real cert or credential.
		if err := b.Secrets.Put(e.ID, "config/POWERWALL_GATEWAY_CA_B64", "VEVTVA=="); err != nil {
			t.Fatal(err)
		}
	}
	for _, bad := range []string{"0.0.0.0/0", "::/0"} {
		if _, err := b.Build(e, e.ID, 1, map[string]string{key: bad}, "test-only-unusable"); err == nil {
			t.Fatalf("v112 forbidden CIDR accepted %s", e.ID)
		}
	}
	return values
}

func verifyV112Profile(t *testing.T, e CatalogEntry, p PreparationProfile) {
	t.Helper()
	// The exact reviewed P011 source has a service name equal to its ID.
	// This is the Agent.Public() documented result, not a general display-name
	// relaxation. Existing signed connector display-name requirements are intact.
	expectedName := "e3dc-rscp-local"
	key := "RSCP_ALLOWED_CIDRS"
	if e.ID == "powerwall-local" {
		expectedName = "Tesla Powerwall 本地能源监测 [powerwall-local]"
		key = "POWERWALL_ALLOWED_CIDRS"
	}
	if e.Public().DisplayName != expectedName || p.ImageID != e.ImageID || p.Entrypoint != "/app" || !p.ReviewedImageMetadata || !slices.Contains(p.Env, key+"=192.0.2.1/32") || !slices.Contains(p.Env, "SERVICE_SYNC_INTERVAL=10s") {
		t.Fatalf("v112 reviewed profile mismatch %s", e.ID)
	}
	if e.ID == "powerwall-local" && (!slices.Contains(p.Env, "POWERWALL_GATEWAY_CA_B64="+secretPrefix+"config/POWERWALL_GATEWAY_CA_B64") || slices.Contains(p.Env, "POWERWALL_GATEWAY_CA_B64=VEVTVA==")) {
		t.Fatal("v112 operator secret reference mismatch")
	}
}
