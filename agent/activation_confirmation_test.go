//go:build linux

package agent

import (
	"context"
	"errors"
	"testing"
	"time"
)

type activationConfirmationEngine struct {
	container        dockerContainer
	onInspect        func(context.Context, dockerContainer) (dockerContainer, bool, error)
	starts, inspects int
}

func (e *activationConfirmationEngine) inspectContainer(ctx context.Context, _ string) (dockerContainer, bool, error) {
	e.inspects++
	if e.onInspect != nil {
		return e.onInspect(ctx, e.container)
	}
	return e.container, true, nil
}
func (e *activationConfirmationEngine) startContainer(context.Context, string) error {
	e.starts++
	return nil
}
func (*activationConfirmationEngine) stopContainer(context.Context, string) error {
	return errors.New("unexpected stop")
}
func (*activationConfirmationEngine) removeContainer(context.Context, string) error {
	return errors.New("unexpected remove")
}

func confirmationFixture(t *testing.T) (*Activator, *activationConfirmationEngine, *Store, ActivationRecord) {
	t.Helper()
	store, _, preparer, _, request := preparedFixture(t)
	prepared := prepareInstance(t, preparer, request.Profile, request.Instance, request.Generation, request.RequestKey)
	engine := &activationConfirmationEngine{container: dockerContainer{ID: prepared.ContainerID, Name: "/" + prepared.ContainerName}}
	a := newActivator(store, preparer, engine)
	record, err := a.Grant(context.Background(), request.Instance, request.Generation, request.RequestKey, "g", time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	return a, engine, store, record
}

func TestActivationConfirmationEventualRunning(t *testing.T) {
	a, e, _, grant := confirmationFixture(t)
	e.onInspect = func(_ context.Context, c dockerContainer) (dockerContainer, bool, error) {
		switch e.inspects {
		case 1:
			return c, true, nil
		case 2:
			return dockerContainer{}, false, errors.New("transient inspection")
		default:
			c.State.Running = true
			return c, true, nil
		}
	}
	got, err := a.Activate(context.Background(), grant.Instance, grant.Generation, grant.RequestKey)
	if err != nil || !got.Started || e.starts != 1 || e.inspects != 3 {
		t.Fatalf("activation: %+v %v starts=%d inspects=%d", got, err, e.starts, e.inspects)
	}
	persisted, err := a.Status(grant.Instance)
	if err != nil || !persisted.StartIntent || !persisted.Started {
		t.Fatalf("receipt: %+v %v", persisted, err)
	}
}

func TestActivationConfirmationReplayedIntentNeverStarts(t *testing.T) {
	a, e, _, grant := confirmationFixture(t)
	disk, err := a.loadLocked()
	if err != nil {
		t.Fatal(err)
	}
	disk.Instances[grant.Instance].StartIntent = true
	if err := a.saveLocked(disk); err != nil {
		t.Fatal(err)
	}
	e.container.State.Running = true
	got, err := a.Activate(context.Background(), grant.Instance, grant.Generation, grant.RequestKey)
	if err != nil || !got.Started || e.starts != 0 {
		t.Fatalf("replayed intent: %+v %v starts=%d", got, err, e.starts)
	}
}

func TestActivationConfirmationRejection(t *testing.T) {
	for _, tc := range []struct {
		name         string
		want         error
		mutate       func(*Activator, *activationConfirmationEngine, *Store, ActivationRecord, context.CancelFunc)
		wantInspects int
		wantStarts   int
	}{
		{"different identity", ErrActivationUnresolved, func(_ *Activator, e *activationConfirmationEngine, _ *Store, _ ActivationRecord, _ context.CancelFunc) {
			e.container.ID = "different"
			e.container.State.Running = true
		}, 1, 1},
		{"missing exact name", ErrActivationUnresolved, func(_ *Activator, e *activationConfirmationEngine, _ *Store, _ ActivationRecord, _ context.CancelFunc) {
			e.onInspect = func(_ context.Context, _ dockerContainer) (dockerContainer, bool, error) {
				return dockerContainer{}, false, nil
			}
		}, 1, 1},
		{"lease expires while inspecting", ErrLeaseExpired, func(a *Activator, e *activationConfirmationEngine, _ *Store, grant ActivationRecord, _ context.CancelFunc) {
			e.onInspect = func(_ context.Context, c dockerContainer) (dockerContainer, bool, error) {
				a.now = func() time.Time { return time.Unix(grant.LeaseExpires, 0) }
				c.State.Running = true
				return c, true, nil
			}
		}, 1, 1},
		{"context canceled while inspecting", context.Canceled, func(_ *Activator, e *activationConfirmationEngine, _ *Store, _ ActivationRecord, cancel context.CancelFunc) {
			e.onInspect = func(_ context.Context, c dockerContainer) (dockerContainer, bool, error) {
				cancel()
				c.State.Running = true
				return c, true, nil
			}
		}, 1, 1},
		{"newer generation during inspection", ErrGenerationStale, func(_ *Activator, e *activationConfirmationEngine, store *Store, grant ActivationRecord, _ context.CancelFunc) {
			e.onInspect = func(_ context.Context, c dockerContainer) (dockerContainer, bool, error) {
				if err := store.AcceptGeneration(grant.Instance, grant.Generation+1); err != nil {
					return dockerContainer{}, false, err
				}
				c.State.Running = true
				return c, true, nil
			}
		}, 1, 1},
		{"revoked grant", ErrRevoked, func(a *Activator, _ *activationConfirmationEngine, _ *Store, grant ActivationRecord, _ context.CancelFunc) {
			if _, err := a.Revoke(context.Background(), grant.Instance, grant.Generation, "test"); err != nil {
				panic(err)
			}
		}, 0, 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			a, e, store, grant := confirmationFixture(t)
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			tc.mutate(a, e, store, grant, cancel)
			got, err := a.Activate(ctx, grant.Instance, grant.Generation, grant.RequestKey)
			if !errors.Is(err, tc.want) || got.Started || e.starts != tc.wantStarts || e.inspects != tc.wantInspects {
				t.Fatalf("activation: %+v %v (expected %v) starts=%d inspects=%d", got, err, tc.want, e.starts, e.inspects)
			}
			persisted, err := a.Status(grant.Instance)
			if err != nil || persisted.Started || persisted.StartIntent != (tc.wantStarts > 0) {
				t.Fatalf("receipt: %+v %v", persisted, err)
			}
		})
	}
}

func TestActivationConfirmationBoundedTimeout(t *testing.T) {
	a, e, _, grant := confirmationFixture(t)
	start := time.Now()
	_, err := a.Activate(context.Background(), grant.Instance, grant.Generation, grant.RequestKey)
	if !errors.Is(err, ErrActivationUnresolved) || e.starts != 1 || e.inspects < 2 || time.Since(start) > 6*time.Second {
		t.Fatalf("activation: %v starts=%d inspects=%d duration=%v", err, e.starts, e.inspects, time.Since(start))
	}
	receipt, err := a.Status(grant.Instance)
	if err != nil || !receipt.StartIntent || receipt.Started {
		t.Fatalf("receipt: %+v %v", receipt, err)
	}
}
