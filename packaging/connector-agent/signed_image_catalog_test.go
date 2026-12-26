//go:build linux

package agent

import (
	"encoding/json"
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
	lock, err := os.ReadFile(filepath.Join(root, "packaging/connector-release.json"))
	var expected struct{ Connectors map[string]json.RawMessage }
	if err != nil || json.Unmarshal(lock, &expected) != nil || len(expected.Connectors) == 0 {
		t.Fatal("missing lock")
	}
	for _, store := range []string{"", "-containerd"} {
		src, err := NewCatalogSource(root+"/plugins/connectors/catalog-linux-"+runtime.GOARCH+store+".json", os.Getenv("TP_TEST_CONNECTORS_TRUST"))
		if err != nil {
			t.Fatal(err)
		}
		all, err := src.Entries()
		if err != nil || len(all) != len(expected.Connectors)+3 {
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
			if _, ok := expected.Connectors[entry.ID]; !ok {
				t.Fatal("unexpected connector", entry.ID)
			}
			_, err = builder.Build(entry, entry.ID, 1, nil, "test-only-unusable")
			if err != nil || entry.Public().DisplayName == entry.ID {
				t.Fatalf("bad entry %s: %v", entry.ID, err)
			}
			count++
		}
		if count != len(expected.Connectors) {
			t.Fatal(count)
		}
		t.Log("verified", runtime.GOARCH, store, count, "connector profiles", len(all), "signed entries")
	}
}
