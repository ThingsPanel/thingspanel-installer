//go:build linux

package agent

import (
	"context"
	"errors"
	"path/filepath"
	"testing"
)

type delayedEngine struct {
	*preparationFixtureEngine
	removes int
	lost    bool
}

func (e *delayedEngine) startContainer(context.Context, string) error { panic("unexpected start") }
func (e *delayedEngine) stopContainer(context.Context, string) error  { panic("unexpected stop") }
func (e *delayedEngine) removeContainer(_ context.Context, id string) error {
	for k, c := range e.containers {
		if c.ID == id && !c.State.Running {
			e.removes++
			delete(e.containers, k)
			if e.lost {
				return errors.New("response lost")
			}
			return nil
		}
	}
	return ErrActivationUnresolved
}
func (e *delayedEngine) delayedIDAbsent(_ context.Context, id string) bool {
	for _, c := range e.containers {
		if c.ID == id {
			return false
		}
	}
	return true
}
func TestRevokedDelayedCreateRecovery(t *testing.T) {
	for _, tc := range []string{"late", "uninstalled", "response lost", "absent", "running", "tamper", "unknown owner", "active", "different image", "not revoked", "altered runtime credential"} {
		t.Run(tc, func(t *testing.T) {
			ctx := context.Background()
			store, _, p, base, req := preparedFixture(t)
			profile := preparationFixtureProfile()
			profile.Name = "managed"
			profile.ReviewedImageMetadata = true
			profile.Env = []string{"TP_PLUGIN_RUNTIME_TOKEN=" + secretPrefix + "identity/1", "CONNECTOR_INSTANCE_ID=instance-a-1"}
			secrets, err := OpenSecretStore(filepath.Join(t.TempDir(), "secrets.json"))
			if err != nil {
				t.Fatal(err)
			}
			if err = secrets.Put(req.Instance, "identity/1", "runtime-test"); err != nil {
				t.Fatal(err)
			}
			p.SetSecrets(secrets)
			if err = p.SetProfile(profile); err != nil {
				t.Fatal(err)
			}
			req.Profile = profile.Name
			engine := &delayedEngine{preparationFixtureEngine: base}
			a := newActivator(store, p, engine)
			base.createError = errors.New("timeout")
			base.omitCreate = true
			obs, err := p.Prepare(ctx, req)
			if err != nil || obs.State != PreparationUnknown || obs.ContainerID != "" {
				t.Fatalf("unknown create: %v %v", obs.State, err)
			}
			if tc != "not revoked" {
				if _, err = a.Revoke(ctx, req.Instance, 1, "replaced"); err != nil {
					t.Fatal(err)
				}
			}
			d, err := load(store.path)
			if err != nil {
				t.Fatal(err)
			}
			r := d.Preparations[req.Instance+"\x00"+req.RequestKey]
			resolved, err := p.resolved(r)
			if err != nil {
				t.Fatal(err)
			}
			create := preparationCreate(resolved, d.HostID)
			c := dockerContainer{ID: preparationHash("late"), Name: "/" + r.ContainerName, Image: profile.ImageID, Config: create.dockerConfig, HostConfig: create.HostConfig}
			c.State.Status = "created"
			entry := CatalogEntry{ID: req.Instance, ImageID: profile.ImageID, Delivery: "on-demand"}
			ok := false
			switch tc {
			case "late":
				ok = true
			case "uninstalled":
				ok = true
				if err = secrets.DeletePrefix(req.Instance, "identity/"); err != nil {
					t.Fatal(err)
				}
				if _, err = a.Revoke(ctx, req.Instance, 3, "replaced"); err != nil {
					t.Fatal(err)
				}
			case "response lost":
				ok = true
				engine.lost = true
			case "running":
				c.State.Running = true
			case "tamper":
				c.HostConfig.Privileged = true
			case "unknown owner":
				c.Config.Labels["io.thingspanel.agent.host"] = "wrong"
			case "different image":
				entry.ImageID = "sha256:" + preparationHash("new")
			case "active":
				c.State.StartedAt = "2026-01-01T00:00:00Z"
			case "altered runtime credential":
				c.Config.Env[1] = "TP_PLUGIN_RUNTIME_TOKEN=other"
			}
			if tc != "absent" {
				engine.containers[r.ContainerName] = c
			}
			if !errors.Is(store.AcceptGeneration(entry.ID, 4), ErrPreparationRecoveryRequired) {
				t.Fatal("store bypassed original protection")
			}
			err = a.reconcileDelayedCreate(ctx, entry, 4)
			if tc == "response lost" {
				if err == nil {
					t.Fatal("lost response accepted prematurely")
				}
				err = a.reconcileDelayedCreate(ctx, entry, 4)
			}
			if (err == nil) != ok {
				t.Fatalf("recovery: %v", err)
			}
			d, err = load(store.path)
			if err != nil {
				t.Fatal(err)
			}
			if base.createCount() != 1 {
				t.Fatal("repeated create")
			}
			if ok {
				if len(d.Preparations) != 0 || len(d.Resources) != 0 || d.MaxGeneration[req.Instance] != 4 || engine.removes != 1 || d.Requests[req.Instance+"\x00"+req.RequestKey].State != "released" {
					t.Fatal("bad retirement")
				}
				if err = store.AcceptGeneration(entry.ID, 1); !errors.Is(err, ErrGenerationStale) {
					t.Fatal("old generation accepted")
				}
			} else if engine.removes != 0 || len(d.Preparations) != 1 || d.MaxGeneration[req.Instance] != 1 {
				t.Fatal("unverified owner changed")
			}
		})
	}
}
