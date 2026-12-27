//go:build linux

package agent

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"testing"
)

const apacheRelease = "plugin-connectors-v1.0.3"

type reviewedConnector struct {
	SourceCommit string `json:"source_commit"`
}

func TestAcceptMarketSignedProfiles(t *testing.T) {
	root := os.Getenv("TP_TEST_CONNECTORS_ROOT")
	if root == "" {
		t.Skip("release catalogs not provided")
	}
	for _, store := range []string{"", "-containerd"} {
		path := root + "/plugins/connectors/catalog-linux-" + runtime.GOARCH + store + ".json"
		raw, err := os.ReadFile(path)
		var catalog struct {
			ReleaseTag string `json:"release_tag"`
			Version    string `json:"version"`
			Plugins    []struct {
				ID           string `json:"id"`
				Version      string `json:"version"`
				SourceCommit string `json:"source_commit"`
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
		if catalog.ReleaseTag == apacheRelease {
			if catalog.Version != "1.5.1" {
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
			if updated != 18 {
				t.Fatalf("expected 18 updated plugins, got %d", updated)
			}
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
			_, err = builder.Build(entry, entry.ID, 1, nil, "test-only-unusable")
			if err != nil || entry.Public().DisplayName == entry.ID {
				t.Fatalf("bad entry %s: %v", entry.ID, err)
			}
			count++
		}
		if count != len(expected) {
			t.Fatal(count)
		}
		t.Log("verified", runtime.GOARCH, store, count, "connector profiles", len(all), "signed entries")
	}
}

// A release selects its reviewed lock set; activating a new signed catalog must
// not weaken the old catalog's exact ID and profile-count checks.
func expectedSignedConnectorIDs(root, tag string) (map[string]reviewedConnector, error) {
	if tag != "plugin-connectors-v1.0.0" && tag != "plugin-connectors-v1.0.1" && tag != "plugin-connectors-v1.0.2" && tag != apacheRelease {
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
	if tag == "plugin-connectors-v1.0.2" || tag == apacheRelease {
		additions, release, previous, err := read("mihome-release.json", 18)
		if err != nil {
			return nil, err
		}
		if release != "plugin-connectors-v1.0.2" || previous != "plugin-connectors-v1.0.1" {
			return nil, fmt.Errorf("incremental lock release relationship mismatch")
		}
		if tag == apacheRelease {
			updates, current, parent, err := read("apache-connectors.json", 18)
			if err != nil {
				return nil, err
			}
			if current != tag || parent != release {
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
		{"unknown-release", "plugin-connectors-v1.0.4", "", 0},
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
