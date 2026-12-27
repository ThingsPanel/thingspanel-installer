//go:build linux

package agent

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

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
func expectedSignedConnectorIDs(root, tag string) (map[string]json.RawMessage, error) {
	if tag != "plugin-connectors-v1.0.0" && tag != "plugin-connectors-v1.0.1" && tag != "plugin-connectors-v1.0.2" {
		return nil, fmt.Errorf("unsupported connector release %q", tag)
	}
	read := func(name string, count int) (map[string]json.RawMessage, string, string, error) {
		raw, err := os.ReadFile(filepath.Join(root, "packaging", name))
		if err != nil {
			return nil, "", "", err
		}
		var lock struct {
			Connectors  map[string]json.RawMessage `json:"connectors"`
			ReleaseTag  string                     `json:"release_tag"`
			PreviousTag string                     `json:"previous_tag"`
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
	if tag == "plugin-connectors-v1.0.2" {
		additions, release, previous, err := read("mihome-release.json", 18)
		if err != nil {
			return nil, err
		}
		if release != tag || previous != "plugin-connectors-v1.0.1" {
			return nil, fmt.Errorf("incremental lock release relationship mismatch")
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
		{"unknown-release", "plugin-connectors-v1.0.3", "", 0},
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
			additions := map[string]json.RawMessage{}
			for i := 0; i < 48; i++ {
				original[fmt.Sprintf("original-%02d", i)] = json.RawMessage(`{}`)
			}
			for i := 0; i < 18; i++ {
				additions[fmt.Sprintf("new-%02d", i)] = json.RawMessage(`{}`)
			}
			release, previous := "plugin-connectors-v1.0.2", "plugin-connectors-v1.0.1"
			switch tc.mutation {
			case "wrong-parent":
				previous = "plugin-connectors-v1.0.0"
			case "wrong-release":
				release = "plugin-connectors-v1.0.3"
			case "duplicate":
				delete(additions, "new-00")
				additions["original-00"] = json.RawMessage(`{}`)
			case "reserved":
				delete(additions, "new-00")
				additions["modbus"] = json.RawMessage(`{}`)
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
				for id := range additions {
					if _, ok := expected[id]; !ok {
						t.Fatal("lost added connector", id)
					}
				}
			}
		})
	}
}
