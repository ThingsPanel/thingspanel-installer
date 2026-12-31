//go:build linux

package agent

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"runtime"
	"strings"
	"testing"
)

const apacheRelease = "plugin-connectors-v1.0.3"
const tp819Release = "plugin-connectors-v1.0.4"
const controlRelease = "plugin-connectors-v1.0.6"
const sessyRelease = "plugin-connectors-v1.0.7"
const shellyRelease = "plugin-connectors-v1.0.8"
const httpPollRelease = "plugin-connectors-v1.0.9"
const batchV110Release = "plugin-connectors-v1.0.10"
const p059V111Release = "plugin-connectors-v1.0.11"

type tp819ImagePin struct {
	ImageID     string `json:"image_id"`
	ManifestID  string `json:"manifest_id"`
	ArchiveSHA  string `json:"image_archive_sha256"`
	ArchiveSize int64  `json:"image_archive_size"`
}
type tp819Candidate struct {
	ID           string                   `json:"id"`
	Version      string                   `json:"version"`
	SourceCommit string                   `json:"source_commit"`
	Images       map[string]tp819ImagePin `json:"images"`
}

func readTP819Candidates(root string) (map[string]tp819Candidate, error) {
	raw, err := os.ReadFile(filepath.Join(root, "packaging", "tp819-v104-lock.json"))
	if err != nil {
		return nil, err
	}
	var lock struct {
		Schema          string           `json:"schema"`
		ReleaseTag      string           `json:"release_tag"`
		PreviousTag     string           `json:"previous_tag"`
		CatalogVersion  string           `json:"catalog_version"`
		PreviousVersion string           `json:"previous_version"`
		Candidates      []tp819Candidate `json:"candidates"`
	}
	if err = json.Unmarshal(raw, &lock); err != nil {
		return nil, err
	}
	if lock.Schema != "tp819-maintainer-release-lock-v1" || lock.ReleaseTag != tp819Release || lock.PreviousTag != apacheRelease || lock.CatalogVersion != "1.6.0" || lock.PreviousVersion != "1.5.1" || len(lock.Candidates) != 26 {
		return nil, fmt.Errorf("invalid TP819 reviewed lock envelope")
	}
	pins := map[string]tp819Candidate{}
	commit := regexp.MustCompile("^[0-9a-f]{40}$")
	digest := regexp.MustCompile("^[0-9a-f]{64}$")
	id := regexp.MustCompile("^[a-z0-9-]+$")
	for _, c := range lock.Candidates {
		if _, dup := pins[c.ID]; dup || !id.MatchString(c.ID) || c.Version != "1.0.1" || !commit.MatchString(c.SourceCommit) || len(c.Images) != 2 {
			return nil, fmt.Errorf("invalid TP819 candidate %q", c.ID)
		}
		for _, arch := range []string{"amd64", "arm64"} {
			i, ok := c.Images[arch]
			if !ok || len(i.ImageID) != 71 || i.ImageID[:7] != "sha256:" || !digest.MatchString(i.ImageID[7:]) || len(i.ManifestID) != 71 || i.ManifestID[:7] != "sha256:" || !digest.MatchString(i.ManifestID[7:]) || !digest.MatchString(i.ArchiveSHA) || i.ArchiveSize <= 0 {
				return nil, fmt.Errorf("invalid TP819 image pin %q/%s", c.ID, arch)
			}
		}
		pins[c.ID] = c
	}
	return pins, nil
}

type reviewedConnector struct {
	SourceCommit string `json:"source_commit"`
}

func TestAcceptMarketSignedProfiles(t *testing.T) {
	root := os.Getenv("TP_TEST_CONNECTORS_ROOT")
	if root == "" {
		t.Skip("release catalogs not provided")
	}
	verifySignedProfiles(t, root, filepath.Join(root, "plugins/connectors"))
	// Before Pages advances, the real v1.0.4 signed release fixture must pass
	// on both native CI architectures. Retain the historical files separately.
	verifySignedProfiles(t, root, filepath.Join(root, "tools/testdata/tp819-v104/plugins/connectors"))
	verifySignedProfiles(t, root, filepath.Join(root, "tools/testdata/tp819-v106/plugins/connectors"))
	verifySignedProfiles(t, root, filepath.Join(root, "tools/testdata/tp819-v107/plugins/connectors"))
	verifySignedProfiles(t, root, filepath.Join(root, "tools/testdata/tp819-v108/plugins/connectors"))
	verifySignedProfiles(t, root, filepath.Join(root, "tools/testdata/tp819-v109/plugins/connectors"))
	verifySignedProfiles(t, root, filepath.Join(root, "tools/testdata/tp819-v110/plugins/connectors"))
	verifySignedProfiles(t, root, filepath.Join(root, "tools/testdata/tp819-v111/plugins/connectors"))
	verifySignedProfiles(t, root, filepath.Join(root, "tools/testdata/tp819-v112/plugins/connectors"))
	verifySignedProfiles(t, root, filepath.Join(root, "tools/testdata/tp819-v113/plugins/connectors"))
	verifySignedProfiles(t, root, filepath.Join(root, "packaging/tuya-v116-production"))
	verifySignedProfiles(t, root, filepath.Join(root, "packaging/nexblue-production"))
	verifySignedProfiles(t, root, filepath.Join(root, "tools/testdata/tp819-v117/plugins/connectors"))
	verifySignedProfiles(t, root, filepath.Join(root, "tools/testdata/tp819-v120/plugins/connectors"))
}
func verifySignedProfiles(t *testing.T, root, catalogDir string) {
	t.Helper()
	for _, store := range []string{"", "-containerd"} {
		path := filepath.Join(catalogDir, "catalog-linux-"+runtime.GOARCH+store+".json")
		raw, err := os.ReadFile(path)
		var catalog struct {
			ReleaseTag string `json:"release_tag"`
			Version    string `json:"version"`
			Plugins    []struct {
				ID            string `json:"id"`
				Version       string `json:"version"`
				SourceCommit  string `json:"source_commit"`
				ImageID       string `json:"image_id"`
				ArchiveSHA    string `json:"image_archive_sha256"`
				ArchiveSize   int64  `json:"image_archive_size"`
				Delivery      string `json:"delivery"`
				ImagePlatform string `json:"image_platform"`
			} `json:"plugins"`
		}
		if err != nil || json.Unmarshal(raw, &catalog) != nil {
			t.Fatal("missing catalog release tag")
		}
		expected, err := expectedSignedConnectorIDs(root, catalog.ReleaseTag)
		if err != nil {
			t.Fatal(err)
		}
		src, err := NewCatalogSource(path, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
		if err != nil {
			t.Fatal(err)
		}
		all, err := src.Entries()
		if err != nil || len(all) != len(expected)+3 {
			t.Fatalf("%d entries %v", len(all), err)
		}
		if catalog.ReleaseTag == apacheRelease || catalog.ReleaseTag == tp819Release {
			expectedVersion := "1.5.1"
			wantUpdated := 18
			if catalog.ReleaseTag == tp819Release {
				expectedVersion = "1.6.0"
				wantUpdated = 44
			}
			if catalog.Version != expectedVersion {
				t.Fatalf("unexpected catalog version %q", catalog.Version)
			}
			updated := 0
			for _, plugin := range catalog.Plugins {
				if pin := expected[plugin.ID].SourceCommit; pin != "" {
					if plugin.Version != "1.0.1" || plugin.SourceCommit != pin {
						t.Fatalf("unreviewed update for %s", plugin.ID)
					}
					updated++
				}
			}
			if updated != wantUpdated {
				t.Fatalf("expected %d pinned plugins, got %d", wantUpdated, updated)
			}
		}
		if catalog.ReleaseTag == tp819Release {
			if len(catalog.Plugins) != 95 || len(expected) != 92 {
				t.Fatal("TP819 exact entry count")
			}
			pins, err := readTP819Candidates(root)
			if err != nil {
				t.Fatal(err)
			}
			oldPath := filepath.Join(root, "tools/testdata/tp819-v103/plugins/connectors", filepath.Base(path))
			oldSource, err := NewCatalogSource(oldPath, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
			if err != nil {
				t.Fatal(err)
			}
			oldEntries, err := oldSource.Entries()
			if err != nil || len(oldEntries) != 69 {
				t.Fatalf("historical signed entries %d %v", len(oldEntries), err)
			}
			var old, actual struct {
				Plugins []json.RawMessage `json:"plugins"`
			}
			oldRaw, err := os.ReadFile(oldPath)
			if err != nil || json.Unmarshal(oldRaw, &old) != nil || json.Unmarshal(raw, &actual) != nil || len(old.Plugins) != 69 || len(actual.Plugins) != 95 {
				t.Fatal("historical catalog envelope")
			}
			for i, oldEntry := range old.Plugins {
				var x, y any
				if json.Unmarshal(oldEntry, &x) != nil || json.Unmarshal(actual.Plugins[i], &y) != nil || !reflect.DeepEqual(x, y) {
					t.Fatalf("original entry %d changed", i)
				}
			}
			seen := map[string]bool{}
			for _, plugin := range catalog.Plugins[69:] {
				pin, ok := pins[plugin.ID]
				image := pin.Images[runtime.GOARCH]
				wantImageID := image.ImageID
				if store == "-containerd" {
					wantImageID = image.ManifestID
				}
				if !ok || seen[plugin.ID] || plugin.Version != pin.Version || plugin.SourceCommit != pin.SourceCommit || plugin.ImageID != wantImageID || plugin.ArchiveSHA != image.ArchiveSHA || plugin.ArchiveSize != image.ArchiveSize || plugin.Delivery != "on-demand" || plugin.ImagePlatform != "linux/"+runtime.GOARCH {
					t.Fatalf("TP819 reviewed candidate mismatch %q", plugin.ID)
				}
				seen[plugin.ID] = true
			}
			if len(seen) != 26 {
				t.Fatal("TP819 lost candidate")
			}
		}
		if catalog.ReleaseTag == controlRelease || catalog.ReleaseTag == sessyRelease || catalog.ReleaseTag == shellyRelease || catalog.ReleaseTag == httpPollRelease || catalog.ReleaseTag == batchV110Release || catalog.ReleaseTag == p059V111Release {
			verifyScopedSignedReplacement(t, root, path, store, catalog.ReleaseTag, catalog.Version, raw)
		}
		if catalog.ReleaseTag == additiveV112Release {
			verifyV112SignedAdditions(t, root, path, store, catalog.Version, raw)
		}
		if catalog.ReleaseTag == modbusV113Release {
			verifyV113SignedReplacement(t, root, path, store, catalog.Version, raw)
		}
		if catalog.ReleaseTag == batchV114Release {
			verifyV114SignedBatch(t, root, path, store, catalog.Version, raw)
		}
		if catalog.ReleaseTag == daliV115Release {
			verifyV115DaliReplacement(t, root, path, store, catalog.Version, raw)
		}
		if catalog.ReleaseTag == tuyaV116Release {
			verifyV116TuyaAddition(t, root, path, store, catalog.Version, raw)
		}
		if catalog.ReleaseTag == nexblueV117Release {
			verifyV117NexblueAddition(t, root, path, store, catalog.Version, raw)
		}
		if catalog.ReleaseTag == p014V120Release {
			verifyV120P014Replacement(t, root, path, store, catalog.Version, raw)
		}
		if catalog.ReleaseTag == p014V121Release {
			verifyV121P014Replacement(t, root, path, store, catalog.Version, raw)
		}
		compatRelease := catalog.ReleaseTag
		if compatRelease == daliV115Release || compatRelease == tuyaV116Release || compatRelease == nexblueV117Release || compatRelease == p014V120Release || compatRelease == p014V121Release {
			compatRelease = batchV114Release
		}
		secrets, err := OpenSecretStore(filepath.Join(t.TempDir(), "secrets.json"))
		if err != nil {
			t.Fatal(err)
		}
		builder := ProfileBuilder{Secrets: secrets, Network: "thingspanel_network"}
		count := 0
		for _, entry := range all {
			if entry.Delivery != "on-demand" {
				continue
			}
			if _, ok := expected[entry.ID]; !ok {
				t.Fatal("unexpected connector", entry.ID)
			}
			var values map[string]string
			if (compatRelease == tp819Release || compatRelease == controlRelease || compatRelease == sessyRelease || compatRelease == shellyRelease || compatRelease == httpPollRelease || compatRelease == batchV110Release || compatRelease == p059V111Release || compatRelease == additiveV112Release || compatRelease == modbusV113Release || compatRelease == batchV114Release) && expected[entry.ID].SourceCommit != "" {
				// Prior 18 updates do not require TP819 operator settings.
				pins, pinErr := readTP819Candidates(root)
				if pinErr != nil {
					t.Fatal(pinErr)
				}
				if _, newConnector := pins[entry.ID]; newConnector {
					if _, missingErr := builder.Build(entry, entry.ID, 1, nil, "test-only-unusable"); missingErr == nil {
						t.Fatalf("missing explicit operator config accepted for %s", entry.ID)
					}
					values = map[string]string{}
					for name, spec := range entry.EnvUser {
						if (compatRelease == controlRelease || compatRelease == sessyRelease || compatRelease == shellyRelease || compatRelease == httpPollRelease || compatRelease == batchV110Release || compatRelease == p059V111Release || compatRelease == additiveV112Release || compatRelease == modbusV113Release || compatRelease == batchV114Release) &&
							((entry.ID == "fritz-aha-local" && name == "FRITZ_CONTROL_ASSETS") || (entry.ID == "sonoff-local" && name == "SONOFF_CONTROL_ASSETS")) {
							if spec.Required || spec.Secret || spec.Default != "{}" {
								t.Fatalf("unexpected default-deny control policy for %s/%s", entry.ID, name)
							}
							continue
						}
						if !spec.Required || spec.Secret || spec.Default != "" {
							t.Fatalf("unexpected operator field policy for %s/%s", entry.ID, name)
						}
						switch {
						case strings.HasSuffix(name, "_ALLOWED_CIDRS"):
							// Documentation address only, injected into a profile unit test; no network traffic.
							values[name] = "192.0.2.1/32"
						case entry.ID == "sma-speedwire-local" && name == "SMA_SPEEDWIRE_INTERFACE":
							values[name] = "fixture0"
						default:
							t.Fatalf("unexpected operator field %s/%s", entry.ID, name)
						}
					}
					if len(values) == 0 {
						t.Fatalf("missing operator field for %s", entry.ID)
					}
				}
			}
			if (compatRelease == additiveV112Release || compatRelease == modbusV113Release || compatRelease == batchV114Release) && isV112Addition(entry.ID) {
				values = v112OperatorValues(t, builder, entry)
				profile, err := builder.Build(entry, entry.ID, 1, values, "test-only-unusable")
				if err != nil {
					t.Fatalf("bad v112 entry %s: %v", entry.ID, err)
				}
				verifyV112Profile(t, entry, profile)
			} else if (catalog.ReleaseTag == tuyaV116Release || catalog.ReleaseTag == nexblueV117Release || catalog.ReleaseTag == p014V120Release || catalog.ReleaseTag == p014V121Release) && entry.ID == "tuya-local" {
				verifyV116TuyaProfile(t, builder, entry)
			} else if (catalog.ReleaseTag == nexblueV117Release || catalog.ReleaseTag == p014V120Release || catalog.ReleaseTag == p014V121Release) && entry.ID == "nexblue-cloud" {
				verifyV117NexblueProfile(t, builder, entry)
			} else if compatRelease == batchV114Release && entry.ID == "pleos-cloud" {
				verifyV114PleosProfile(t, builder, entry)
			} else {
				_, err = builder.Build(entry, entry.ID, 1, values, "test-only-unusable")
				if err != nil || entry.Public().DisplayName == entry.ID {
					t.Fatalf("bad entry %s: %v", entry.ID, err)
				}
			}
			count++
		}
		if count != len(expected) {
			t.Fatal(count)
		}
		t.Log("verified", runtime.GOARCH, store, count, "connector profiles", len(all), "signed entries")
	}
}

// Verify expressly reviewed later signed catalogs against immutable
// production-signed predecessor fixtures and their own exact candidate locks.
// This is test-only; the runtime catalog loader and signature root are unchanged.
func verifyScopedSignedReplacement(t *testing.T, root, path, store, tag, version string, raw []byte) {
	t.Helper()
	pins := map[string]tp819Candidate{}
	var predecessor, wantVersion string
	wantPluginVersion := "1.0.2"
	if tag == controlRelease {
		predecessor, wantVersion = "tp819-v104", "1.6.2"
		data, err := os.ReadFile(filepath.Join(root, "packaging/control-v106-draft-lock.json"))
		if err != nil {
			t.Fatal(err)
		}
		var lock struct {
			Schema         string `json:"schema"`
			ReleaseTag     string `json:"release_tag"`
			CatalogVersion string `json:"catalog_version"`
			Reviewed       map[string]struct {
				Handoff tp819Candidate `json:"handoff"`
			} `json:"reviewed"`
		}
		if json.Unmarshal(data, &lock) != nil || lock.Schema != "tp819-control-v106-draft-lock-v1" || lock.ReleaseTag != tag || lock.CatalogVersion != wantVersion || len(lock.Reviewed) != 3 {
			t.Fatal("invalid v106 reviewed lock")
		}
		for _, id := range []string{"fritz-aha-local", "shelly-local", "sonoff-local"} {
			item, ok := lock.Reviewed[id]
			if !ok || item.Handoff.ID != id {
				t.Fatalf("reviewed v106 candidate absent: %s", id)
			}
			pins[id] = item.Handoff
		}
	} else if tag == sessyRelease {
		predecessor, wantVersion = "tp819-v106", "1.6.3"
		data, err := os.ReadFile(filepath.Join(root, "packaging/sessy-v107-draft-lock.json"))
		if err != nil {
			t.Fatal(err)
		}
		var lock struct {
			Schema         string         `json:"schema"`
			ReleaseTag     string         `json:"release_tag"`
			CatalogVersion string         `json:"catalog_version"`
			Handoff        tp819Candidate `json:"handoff"`
		}
		if json.Unmarshal(data, &lock) != nil || lock.Schema != "tp819-sessy-v107-draft-lock-v1" || lock.ReleaseTag != tag || lock.CatalogVersion != wantVersion || lock.Handoff.ID != "sessy-local" {
			t.Fatal("invalid v107 reviewed lock")
		}
		pins["sessy-local"] = lock.Handoff
	} else if tag == shellyRelease {
		predecessor, wantVersion = "tp819-v107", "1.6.4"
		wantPluginVersion = "1.0.3"
		data, err := os.ReadFile(filepath.Join(root, "packaging/shelly-v108-draft-lock.json"))
		if err != nil {
			t.Fatal(err)
		}
		var lock struct {
			Schema         string         `json:"schema"`
			ReleaseTag     string         `json:"release_tag"`
			CatalogVersion string         `json:"catalog_version"`
			Handoff        tp819Candidate `json:"handoff"`
		}
		if json.Unmarshal(data, &lock) != nil || lock.Schema != "tp819-shelly-v108-draft-lock-v1" || lock.ReleaseTag != tag || lock.CatalogVersion != wantVersion || lock.Handoff.ID != "shelly-local" || lock.Handoff.Version != wantPluginVersion || lock.Handoff.SourceCommit != "858da57e8dc9aefa92fc173d4ff7c86c75c25dde" {
			t.Fatal("invalid v108 reviewed lock")
		}
		pins["shelly-local"] = lock.Handoff
	} else if tag == httpPollRelease {
		predecessor, wantVersion = "tp819-v108", "1.6.5"
		wantPluginVersion = "1.1.1"
		data, err := os.ReadFile(filepath.Join(root, "packaging/http-poll-v109-draft-lock.json"))
		if err != nil {
			t.Fatal(err)
		}
		var lock struct {
			Schema         string         `json:"schema"`
			ReleaseTag     string         `json:"release_tag"`
			CatalogVersion string         `json:"catalog_version"`
			Handoff        tp819Candidate `json:"handoff"`
		}
		if json.Unmarshal(data, &lock) != nil || lock.Schema != "tp819-http-poll-v109-draft-lock-v1" || lock.ReleaseTag != tag || lock.CatalogVersion != wantVersion || lock.Handoff.ID != "http-poll" || lock.Handoff.Version != wantPluginVersion || lock.Handoff.SourceCommit != "00de0512b7ab19ca86ff6e1aec228653853c86d9" {
			t.Fatal("invalid v109 reviewed lock")
		}
		// Exact package pins from the reviewed candidate, never inferred from a catalog.
		wanted := map[string]tp819ImagePin{
			"amd64": {ImageID: "sha256:2b75c4aa415e31dfc14585462644666034d27091ab042887e60f13d542bf55c7", ManifestID: "sha256:b1e8d0c5eed8cf0d9f97321e1f31a30584dfb4ebe501fa4d65fb4dcc1dfcd04a", ArchiveSHA: "cccbed293ee18951c57c5be27bce5747aae4c9813eb045020eb1b06949d93e6f", ArchiveSize: 6758400},
			"arm64": {ImageID: "sha256:1e72e325d110efd6202eab9ceb5f3cbaaa09e3732e63c88eb9dec7cdbb88b49c", ManifestID: "sha256:995c47b91642a305463f13b4965f66d3e925af89aa50f7b6468ce95c278cc7f7", ArchiveSHA: "8bfbfa21cd4a2bfa328d861abccd526dd85c989c22cdb0993ab79eabc8741bb4", ArchiveSize: 7004160},
		}
		if !reflect.DeepEqual(lock.Handoff.Images, wanted) {
			t.Fatal("v109 exact reviewed artifact pins changed")
		}
		pins["http-poll"] = lock.Handoff
	} else if tag == batchV110Release {
		predecessor, wantVersion = "tp819-v109", "1.6.6"
		data, err := os.ReadFile(filepath.Join(root, "packaging/v110-batch-draft-lock.json"))
		if err != nil {
			t.Fatal(err)
		}
		var lock struct {
			Schema         string `json:"schema"`
			ReleaseTag     string `json:"release_tag"`
			CatalogVersion string `json:"catalog_version"`
			Reviewed       map[string]struct {
				Handoff tp819Candidate `json:"handoff"`
			} `json:"reviewed"`
		}
		if json.Unmarshal(data, &lock) != nil || lock.Schema != "tp819-v110-batch-draft-lock-v1" || lock.ReleaseTag != tag || lock.CatalogVersion != wantVersion || len(lock.Reviewed) != 2 {
			t.Fatal("invalid reviewed v110 two-target lock")
		}
		// Exact two source and dual-architecture package pins from the independently
		// reviewed root lock; never infer allowed pins from the new signed catalog.
		wanted := map[string]tp819Candidate{
			"homematic-local": {ID: "homematic-local", Version: "1.0.2", SourceCommit: "a1ab86ebeb09bb52fa2e065ebaf937877c458489", Images: map[string]tp819ImagePin{
				"amd64": {ImageID: "sha256:9ed8de5f732821172cd67545b536ec935bc93c3810b1cc25045a7ba0ac09166b", ManifestID: "sha256:f2c933337f3d030a88a0d259f7f98e8ba5da8968cf93f23afaf9d048f0a6b7f9", ArchiveSHA: "07ca9f3ba06351c09dd2c7b9c6496a19cc98bd0bbc1a73734659faa66702cda5", ArchiveSize: 6768640},
				"arm64": {ImageID: "sha256:4c7609f56e61134a6e31e73e04d74fc490826a806c2a601dd973b1c90885d562", ManifestID: "sha256:88d1448b3b10ac22efd0afb66807aff4a15592fcd70fa322da46728b96db027b", ArchiveSHA: "bfef46bf23a5c3151a446c5a480536104314d794bcff7548a4493041425eec28", ArchiveSize: 7014400},
			}},
			"shelly-local": {ID: "shelly-local", Version: "1.0.4", SourceCommit: "518cc0735cc83e3d53ea6cb7e1e85fcd55f2176a", Images: map[string]tp819ImagePin{
				"amd64": {ImageID: "sha256:516108c882f4bd2e2ddb176871836a5ec2fcdd673220ed078327686ead6295ef", ManifestID: "sha256:68c8d5405340df18b63bae62f2852ed17a195480fa18a387b85de9dcf22eb986", ArchiveSHA: "a3979ac7d08d47b7e6e830602e01bcbca9e831b24c88dca422ed7c3b897b0036", ArchiveSize: 6778880},
				"arm64": {ImageID: "sha256:ff95b91fd5e4eea7fd7d90df436b3f67911a2b3ddbb7fbf47ed140c1b4ab1e92", ManifestID: "sha256:52942c305f31b51fc862783e0c224e3533e24450e8eccef9773b3dcc44490d37", ArchiveSHA: "cb1d127926f44467a12adba8fa33dbdbf3e4a792c3c0ca4d1a4645bd29af8aa4", ArchiveSize: 7024640},
			}},
		}
		for id, pin := range wanted {
			row, ok := lock.Reviewed[id]
			if !ok || !reflect.DeepEqual(row.Handoff, pin) {
				t.Fatalf("v110 exact reviewed candidate changed %s", id)
			}
			pins[id] = row.Handoff
		}
	} else if tag == p059V111Release {
		predecessor, wantVersion = "tp819-v110", "1.6.7"
		data, err := os.ReadFile(filepath.Join(root, "packaging/v111-p059-draft-lock.json"))
		if err != nil {
			t.Fatal(err)
		}
		var lock struct {
			Schema         string         `json:"schema"`
			ReleaseTag     string         `json:"release_tag"`
			CatalogVersion string         `json:"catalog_version"`
			Handoff        tp819Candidate `json:"handoff"`
		}
		if json.Unmarshal(data, &lock) != nil || lock.Schema != "tp819-v111-p059-draft-lock-v1" || lock.ReleaseTag != tag || lock.CatalogVersion != wantVersion || lock.Handoff.ID != "tinkerforge-warp-ws-local" || lock.Handoff.Version != wantPluginVersion || lock.Handoff.SourceCommit != "18c2d192e26cdb070e47ba1cd362d2953326ecac" {
			t.Fatal("invalid reviewed v111 P059 lock")
		}
		wanted := map[string]tp819ImagePin{
			"amd64": {ImageID: "sha256:28775139bee6ecef4b6d24f3857408384331b68ab83f90f0e7cff39351d6cea8", ManifestID: "sha256:935c81c133cabceccbce3387bb9f985a71ac63ad9db6ad0af72e0b3fbb66d792", ArchiveSHA: "1b96f062ea61c5be5df27a8a6375b32dac523b65a0c569c7f3ba27725d542652", ArchiveSize: 6737920},
			"arm64": {ImageID: "sha256:b781bd371b3af0ed25f9438722739d2b195e2f2e8a68fdd74a31e0d58fa6ada3", ManifestID: "sha256:75e3d5cebfa7ddcda4605871c993d3b7a04423225adee2098b06fc69c21e0402", ArchiveSHA: "0008a6f04937d2436b5c2cef463c85b8007ce0ae2d83b976f53eef5bcf704755", ArchiveSize: 6973440},
		}
		if !reflect.DeepEqual(lock.Handoff.Images, wanted) {
			t.Fatal("v111 exact reviewed P059 image pins changed")
		}
		pins[lock.Handoff.ID] = lock.Handoff
	} else {
		t.Fatal("unexpected replacement release")
	}
	if version != wantVersion {
		t.Fatalf("unexpected replacement catalog version %q", version)
	}
	oldPath := filepath.Join(root, "tools/testdata", predecessor, "plugins/connectors", filepath.Base(path))
	oldSource, err := NewCatalogSource(oldPath, os.Getenv("TP_TEST_CONNECTORS_TRUST"))
	if err != nil {
		t.Fatal(err)
	}
	oldEntries, err := oldSource.Entries()
	if err != nil || len(oldEntries) != 95 {
		t.Fatalf("historical signed entries %d %v", len(oldEntries), err)
	}
	oldRaw, err := os.ReadFile(oldPath)
	var before, after struct {
		Plugins []json.RawMessage `json:"plugins"`
	}
	if err != nil || json.Unmarshal(oldRaw, &before) != nil || json.Unmarshal(raw, &after) != nil || len(before.Plugins) != 95 || len(after.Plugins) != 95 {
		t.Fatal("replacement catalog envelope")
	}
	seen := map[string]bool{}
	for i, prevRaw := range before.Plugins {
		var prev, next map[string]any
		if json.Unmarshal(prevRaw, &prev) != nil || json.Unmarshal(after.Plugins[i], &next) != nil || prev["id"] != next["id"] {
			t.Fatalf("replacement ID/order changed at %d", i)
		}
		id, ok := next["id"].(string)
		if !ok || seen[id] {
			t.Fatalf("invalid duplicate replacement ID %q", id)
		}
		seen[id] = true
		pin, replaced := pins[id]
		if !replaced {
			if !reflect.DeepEqual(prev, next) {
				t.Fatalf("unrelated replacement entry changed %s", id)
			}
			continue
		}
		image, ok := pin.Images[runtime.GOARCH]
		wantImageID := image.ImageID
		if store == "-containerd" {
			wantImageID = image.ManifestID
		}
		wantTargetVersion := wantPluginVersion
		if tag == batchV110Release {
			wantTargetVersion = map[string]string{"homematic-local": "1.0.2", "shelly-local": "1.0.4"}[id]
		}
		if !ok || len(pin.Images) != 2 || pin.ID != id || pin.Version != wantTargetVersion || !regexp.MustCompile("^[0-9a-f]{40}$").MatchString(pin.SourceCommit) || pin.SourceCommit == prev["source_commit"] || image.ImageID == image.ManifestID || !regexp.MustCompile("^sha256:[0-9a-f]{64}$").MatchString(wantImageID) || !regexp.MustCompile("^[0-9a-f]{64}$").MatchString(image.ArchiveSHA) || image.ArchiveSize <= 0 || next["version"] != pin.Version || next["source_commit"] != pin.SourceCommit || next["image_id"] != wantImageID || next["image_archive_sha256"] != image.ArchiveSHA || next["image_archive_size"] != float64(image.ArchiveSize) || next["image_platform"] != "linux/"+runtime.GOARCH || next["delivery"] != "on-demand" {
			t.Fatalf("reviewed replacement image mismatch %s", id)
		}
		// Runtime security fields and required operator policy never change.
		for _, key := range []string{"id", "kind", "entrypoint", "args", "identity", "health", "env", "delivery", "image_platform"} {
			if !reflect.DeepEqual(prev[key], next[key]) {
				t.Fatalf("replacement runtime changed %s/%s", id, key)
			}
		}
		oldUser, ok1 := prev["env_user"].(map[string]any)
		newUser, ok2 := next["env_user"].(map[string]any)
		if !ok1 || !ok2 {
			t.Fatalf("operator policy absent %s", id)
		}
		for k, v := range oldUser {
			if !reflect.DeepEqual(v, newUser[k]) {
				t.Fatalf("operator policy changed %s/%s", id, k)
			}
		}
		extra := ""
		if tag == controlRelease && id == "fritz-aha-local" {
			extra = "FRITZ_CONTROL_ASSETS"
		}
		if tag == controlRelease && id == "sonoff-local" {
			extra = "SONOFF_CONTROL_ASSETS"
		}
		wantLen := len(oldUser)
		if extra != "" {
			wantLen++
			v, ok := newUser[extra].(map[string]any)
			if !ok || v["required"] != false || v["secret"] != false || v["default"] != "{}" {
				t.Fatalf("default-deny extra control field mismatch %s", id)
			}
		}
		if len(newUser) != wantLen {
			t.Fatalf("unexpected operator fields %s", id)
		}
		if tag == httpPollRelease && id == "http-poll" {
			// Stock P001 remains telemetry-only; an owner-backend candidate
			// is not authorization for default control.
			wantEnv := []any{
				"CONNECTOR_SERVICE_IDENTIFIER=http-poll",
				"CONNECTOR_INSTANCE_ID=http-poll-1",
				"THINGSPANEL_BACKEND_URL=http://backend:9999",
				"TP_MQTT_BROKER=tcp://mosquitto:1883",
				"SERVICE_SYNC_INTERVAL=10s",
			}
			if !reflect.DeepEqual(next["env"], wantEnv) || len(newUser) != 1 {
				t.Fatal("v109 HTTP poll default runtime/monitoring policy changed")
			}
			cidr, ok := newUser["HTTP_POLL_ALLOWED_CIDRS"].(map[string]any)
			if !ok || len(cidr) != 4 || cidr["required"] != true || cidr["secret"] != false || cidr["default"] != nil || cidr["pattern"] != "[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8])(?: *, *[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8]))*" {
				t.Fatal("v109 HTTP poll required explicit CIDR policy changed")
			}
		}

		if tag == batchV110Release {
			// No new runtime/env/control switches in the signed catalog; only exact
			// per-voucher scoped controls already proven in the candidate.
			wantEnv := []any{
				"CONNECTOR_SERVICE_IDENTIFIER=" + id,
				"CONNECTOR_INSTANCE_ID=" + id + "-1",
				"THINGSPANEL_BACKEND_URL=http://backend:9999",
				"TP_MQTT_BROKER=tcp://mosquitto:1883",
				"SERVICE_SYNC_INTERVAL=10s",
			}
			if !reflect.DeepEqual(next["env"], wantEnv) || len(newUser) != 1 {
				t.Fatalf("v110 required runtime changed %s", id)
			}
			key := map[string]string{"homematic-local": "HOMEMATIC_ALLOWED_CIDRS", "shelly-local": "SHELLY_ALLOWED_CIDRS"}[id]
			cidr, ok := newUser[key].(map[string]any)
			if !ok || len(cidr) != 4 || cidr["required"] != true || cidr["secret"] != false || cidr["default"] != nil || cidr["pattern"] != "[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8])(?: *, *[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8]))*" {
				t.Fatalf("v110 required explicit CIDR policy changed %s", id)
			}
		}

		if tag == p059V111Release {
			wantEnv := []any{"CONNECTOR_SERVICE_IDENTIFIER=" + id, "CONNECTOR_INSTANCE_ID=" + id + "-1", "THINGSPANEL_BACKEND_URL=http://backend:9999", "TP_MQTT_BROKER=tcp://mosquitto:1883", "SERVICE_SYNC_INTERVAL=10s"}
			if !reflect.DeepEqual(next["env"], wantEnv) || len(newUser) != 1 {
				t.Fatal("v111 required runtime changed")
			}
			cidr, ok := newUser["WARP_ALLOWED_CIDRS"].(map[string]any)
			if !ok || len(cidr) != 4 || cidr["required"] != true || cidr["secret"] != false || cidr["default"] != nil || cidr["pattern"] != "[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8])(?: *, *[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8]))*" {
				t.Fatal("v111 required explicit CIDR changed")
			}
		}

		oldPlatform, ok1 := prev["platform"].(map[string]any)
		newPlatform, ok2 := next["platform"].(map[string]any)
		if !ok1 || !ok2 {
			t.Fatalf("platform policy absent %s", id)
		}
		for _, key := range []string{"binding", "service_identifier", "http_port", "network_alias"} {
			if !reflect.DeepEqual(oldPlatform[key], newPlatform[key]) {
				t.Fatalf("replacement platform changed %s/%s", id, key)
			}
		}
		op, ok1 := oldPlatform["service_plugin"].(map[string]any)
		np, ok2 := newPlatform["service_plugin"].(map[string]any)
		if !ok1 || !ok2 || !reflect.DeepEqual(op["config"], np["config"]) || !reflect.DeepEqual(op["service_type"], np["service_type"]) {
			t.Fatalf("replacement service changed %s", id)
		}
	}
	for id := range pins {
		if !seen[id] {
			t.Fatalf("reviewed replacement absent %s", id)
		}
	}
}

// A release selects its reviewed lock set; activating a new signed catalog must
// not weaken the old catalog's exact ID and profile-count checks.
func expectedSignedConnectorIDs(root, tag string) (map[string]reviewedConnector, error) {
	// The exact signed replacement checks separately prove the allowed source/image deltas.
	// v112 and its exact scoped v113 successor admit the two reviewed new IDs; held v105 remains excluded.
	p014V121 := tag == p014V121Release
	p014V120 := tag == p014V120Release
	nexblue := tag == nexblueV117Release || p014V120 || p014V121
	tuya := tag == tuyaV116Release || nexblue
	batch := tag == batchV114Release || tag == daliV115Release || tuya
	additive := tag == additiveV112Release || tag == modbusV113Release || batch
	if tag == controlRelease || tag == sessyRelease || tag == shellyRelease || tag == httpPollRelease || tag == batchV110Release || tag == p059V111Release || additive {
		tag = tp819Release
	}
	if tag != "plugin-connectors-v1.0.0" && tag != "plugin-connectors-v1.0.1" && tag != "plugin-connectors-v1.0.2" && tag != apacheRelease && tag != tp819Release {
		return nil, fmt.Errorf("unsupported connector release %q", tag)
	}
	read := func(name string, count int) (map[string]reviewedConnector, string, string, error) {
		raw, err := os.ReadFile(filepath.Join(root, "packaging", name))
		if err != nil {
			return nil, "", "", err
		}
		var lock struct {
			Connectors  map[string]reviewedConnector `json:"connectors"`
			ReleaseTag  string                       `json:"release_tag"`
			PreviousTag string                       `json:"previous_tag"`
		}
		if err := json.Unmarshal(raw, &lock); err != nil {
			return nil, "", "", err
		}
		if len(lock.Connectors) != count {
			return nil, "", "", fmt.Errorf("%s: expected %d connectors", name, count)
		}
		return lock.Connectors, lock.ReleaseTag, lock.PreviousTag, nil
	}
	expected, _, _, err := read("connector-release.json", 48)
	if err != nil {
		return nil, err
	}
	if tag == "plugin-connectors-v1.0.2" || tag == apacheRelease || tag == tp819Release {
		additions, release, previous, err := read("mihome-release.json", 18)
		if err != nil {
			return nil, err
		}
		if release != "plugin-connectors-v1.0.2" || previous != "plugin-connectors-v1.0.1" {
			return nil, fmt.Errorf("incremental lock release relationship mismatch")
		}
		if tag == apacheRelease || tag == tp819Release {
			updates, current, parent, err := read("apache-connectors.json", 18)
			if err != nil {
				return nil, err
			}
			if current != apacheRelease || parent != release {
				return nil, fmt.Errorf("update lock release relationship mismatch")
			}
			validCommit := regexp.MustCompile("^[0-9a-f]{40}$")
			for id, update := range updates {
				prior, ok := additions[id]
				if !ok || !validCommit.MatchString(update.SourceCommit) || prior.SourceCommit == update.SourceCommit {
					return nil, fmt.Errorf("invalid source replacement for %q", id)
				}
			}
			additions = updates
		}
		for id, entry := range additions {
			if _, duplicate := expected[id]; duplicate {
				return nil, fmt.Errorf("duplicate connector ID %q", id)
			}
			expected[id] = entry
		}
	}
	if tag == tp819Release {
		pins, err := readTP819Candidates(root)
		if err != nil {
			return nil, err
		}
		for id, pin := range pins {
			if _, dup := expected[id]; dup {
				return nil, fmt.Errorf("duplicate TP819 connector %q", id)
			}
			expected[id] = reviewedConnector{SourceCommit: pin.SourceCommit}
		}
	}
	if additive {
		for id, pin := range v112ExpectedCandidates() {
			if _, duplicate := expected[id]; duplicate {
				return nil, fmt.Errorf("duplicate v112 connector %q", id)
			}
			expected[id] = reviewedConnector{SourceCommit: pin.SourceCommit}
		}
	}
	if batch {
		if _, dup := expected["pleos-cloud"]; dup {
			return nil, fmt.Errorf("duplicate v114 connector")
		}
		expected["pleos-cloud"] = reviewedConnector{SourceCommit: v114PleosSource}
	}
	if tuya {
		if _, dup := expected["tuya-local"]; dup {
			return nil, fmt.Errorf("duplicate v116 connector")
		}
		expected["tuya-local"] = reviewedConnector{SourceCommit: v116TuyaSource}
	}
	if nexblue {
		if _, dup := expected["nexblue-cloud"]; dup {
			return nil, fmt.Errorf("duplicate v117 connector")
		}
		expected["nexblue-cloud"] = reviewedConnector{SourceCommit: v117NexblueSource}
	}
	if p014V120 || p014V121 {
		if _, ok := expected["energy-data"]; !ok {
			return nil, fmt.Errorf("missing reviewed P014 predecessor")
		}
		expected["energy-data"] = reviewedConnector{SourceCommit: v120P014Source}
		if p014V121 {
			expected["energy-data"] = reviewedConnector{SourceCommit: v121P014Source}
		}
	}
	for _, base := range []string{"homeassistant", "http-adapter", "modbus"} {
		if _, reserved := expected[base]; reserved {
			return nil, fmt.Errorf("reserved connector ID %q", base)
		}
	}
	return expected, nil
}

func TestSignedConnectorReleaseExpectations(t *testing.T) {
	for _, tc := range []struct {
		name, tag, mutation string
		want                int
	}{
		{"original51", "plugin-connectors-v1.0.0", "missing-increment", 51},
		{"maintenance51", "plugin-connectors-v1.0.1", "invalid-increment", 51},
		{"incremental69", "plugin-connectors-v1.0.2", "", 69},
		{"updated69", apacheRelease, "", 69},
		{"unknown-release", "plugin-connectors-v1.0.5", "", 0},
		{"missing-update", apacheRelease, "missing-update", 0},
		{"wrong-update-parent", apacheRelease, "wrong-update-parent", 0},
		{"wrong-update-release", apacheRelease, "wrong-update-release", 0},
		{"wrong-update-id", apacheRelease, "wrong-update-id", 0},
		{"incomplete-update", apacheRelease, "incomplete-update", 0},
		{"missing-update-pin", apacheRelease, "missing-update-pin", 0},
		{"stale-update-pin", apacheRelease, "stale-update-pin", 0},
		{"missing-increment", "plugin-connectors-v1.0.2", "missing-increment", 0},
		{"wrong-parent", "plugin-connectors-v1.0.2", "wrong-parent", 0},
		{"wrong-release", "plugin-connectors-v1.0.2", "wrong-release", 0},
		{"duplicate-id", "plugin-connectors-v1.0.2", "duplicate", 0},
		{"reserved-id", "plugin-connectors-v1.0.2", "reserved", 0},
		{"incomplete-original", "plugin-connectors-v1.0.1", "incomplete-original", 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			root := t.TempDir()
			dir := filepath.Join(root, "packaging")
			if err := os.Mkdir(dir, 0700); err != nil {
				t.Fatal(err)
			}
			original := map[string]json.RawMessage{}
			additions := map[string]reviewedConnector{}
			updates := map[string]reviewedConnector{}
			for i := 0; i < 48; i++ {
				original[fmt.Sprintf("original-%02d", i)] = json.RawMessage(`{}`)
			}
			for i := 0; i < 18; i++ {
				id := fmt.Sprintf("new-%02d", i)
				additions[id] = reviewedConnector{SourceCommit: fmt.Sprintf("%040x", i+1)}
				updates[id] = reviewedConnector{SourceCommit: fmt.Sprintf("%040x", i+101)}
			}
			release, previous := "plugin-connectors-v1.0.2", "plugin-connectors-v1.0.1"
			current, parent := apacheRelease, release
			switch tc.mutation {
			case "wrong-update-parent":
				parent = previous
			case "wrong-update-release":
				current = release
			case "wrong-update-id":
				updates["unrelated"] = updates["new-00"]
				delete(updates, "new-00")
			case "incomplete-update":
				delete(updates, "new-00")
			case "missing-update-pin":
				updates["new-00"] = reviewedConnector{}
			case "stale-update-pin":
				updates["new-00"] = additions["new-00"]
			case "wrong-parent":
				previous = "plugin-connectors-v1.0.0"
			case "wrong-release":
				release = "plugin-connectors-v1.0.3"
			case "duplicate":
				delete(additions, "new-00")
				additions["original-00"] = reviewedConnector{}
			case "reserved":
				delete(additions, "new-00")
				additions["modbus"] = reviewedConnector{}
			case "incomplete-original":
				delete(original, "original-00")
			}
			write := func(name string, data any) {
				raw, err := json.Marshal(data)
				if err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(filepath.Join(dir, name), raw, 0600); err != nil {
					t.Fatal(err)
				}
			}
			write("connector-release.json", map[string]any{"connectors": original})
			if tc.mutation != "missing-increment" {
				if tc.mutation == "invalid-increment" {
					write("mihome-release.json", "invalid lock")
				} else {
					write("mihome-release.json", map[string]any{"connectors": additions, "release_tag": release, "previous_tag": previous})
				}
			}
			if tc.mutation != "missing-update" {
				write("apache-connectors.json", map[string]any{"connectors": updates, "release_tag": current, "previous_tag": parent})
			}
			expected, err := expectedSignedConnectorIDs(root, tc.tag)
			if tc.want == 0 {
				if err == nil {
					t.Fatal("accepted invalid release locks")
				}
				return
			}
			if err != nil || len(expected)+3 != tc.want {
				t.Fatalf("expected %d signed entries, got %d: %v", tc.want, len(expected)+3, err)
			}
			for id := range original {
				if _, ok := expected[id]; !ok {
					t.Fatal("lost original connector", id)
				}
			}
			if tc.want == 69 {
				if tc.tag == apacheRelease {
					additions = updates
				}
				for id, reviewed := range additions {
					if pin, ok := expected[id]; !ok || pin != reviewed {
						t.Fatal("lost reviewed connector", id)
					}
				}
			}
		})
	}
}

// Verify the new lock separately without changing legacy release test fixtures.
func TestTP819ReviewedLockRejectsMutations(t *testing.T) {
	root := os.Getenv("TP_TEST_CONNECTORS_ROOT")
	if root == "" {
		t.Skip("release catalogs not provided")
	}
	expected, err := expectedSignedConnectorIDs(root, tp819Release)
	if err != nil || len(expected) != 92 {
		t.Fatalf("TP819 reviewed set %d %v", len(expected), err)
	}
	raw, err := os.ReadFile(filepath.Join(root, "packaging", "tp819-v104-lock.json"))
	if err != nil {
		t.Fatal(err)
	}
	for _, kind := range []string{"wrong-parent", "wrong-version", "missing-candidate", "duplicate-id", "bad-source", "bad-digest", "missing-arch", "zero-archive"} {
		t.Run(kind, func(t *testing.T) {
			var obj map[string]any
			if json.Unmarshal(raw, &obj) != nil {
				t.Fatal("lock parse")
			}
			candidates := obj["candidates"].([]any)
			first := candidates[0].(map[string]any)
			images := first["images"].(map[string]any)
			amd64 := images["amd64"].(map[string]any)
			switch kind {
			case "wrong-parent":
				obj["previous_tag"] = "plugin-connectors-v1.0.2"
			case "wrong-version":
				obj["catalog_version"] = "1.5.1"
			case "missing-candidate":
				obj["candidates"] = candidates[:25]
			case "duplicate-id":
				first["id"] = candidates[1].(map[string]any)["id"]
			case "bad-source":
				first["source_commit"] = "missing"
			case "bad-digest":
				amd64["image_archive_sha256"] = "missing"
			case "missing-arch":
				delete(images, "arm64")
			case "zero-archive":
				amd64["image_archive_size"] = 0
			}
			tmp := t.TempDir()
			dir := filepath.Join(tmp, "packaging")
			if err := os.Mkdir(dir, 0700); err != nil {
				t.Fatal(err)
			}
			bytes, err := json.Marshal(obj)
			if err != nil {
				t.Fatal(err)
			}
			if err = os.WriteFile(filepath.Join(dir, "tp819-v104-lock.json"), bytes, 0600); err != nil {
				t.Fatal(err)
			}
			if _, err = readTP819Candidates(tmp); err == nil {
				t.Fatal("accepted invalid TP819 lock")
			}
		})
	}
}
