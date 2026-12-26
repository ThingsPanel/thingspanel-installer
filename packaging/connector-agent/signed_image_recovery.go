//go:build linux

package agent

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"strings"
)

var errDelayedCreate = errors.New("waiting for Docker to confirm the original create request")

const retiringDelayed = "REVOKED_LATE_CREATE_RETIRING"

// A timed-out create can finish after the first inspect. Only a revoked,
// never-started, fully identified container can be retired. No second create
// is dispatched here. Absence alone is never evidence of a failed create.
func (a *Activator) reconcileDelayedCreate(ctx context.Context, entry CatalogEntry, next uint64) error {
	if ctx == nil || !valid(entry.ID) || entry.Delivery != "on-demand" || !validImageID(entry.ImageID) {
		return ErrPreparationPolicy
	}
	return withLock(a.path, func() error {
		acts, err := a.loadLocked()
		if err != nil {
			return err
		}
		rev := acts.Instances[entry.ID]
		if rev == nil || rev.Instance != entry.ID || !rev.Revoked || rev.StartIntent || rev.Started || rev.StopIntent || rev.ContainerID != "" || rev.ContainerName != "" || rev.Generation >= next {
			return ErrActivationUnresolved
		}
		return withLock(a.store.path, func() error {
			d, err := load(a.store.path)
			if err != nil {
				return err
			}
			old := d.MaxGeneration[entry.ID]
			if old == 0 || old >= next || rev.Generation < old {
				return ErrGenerationStale
			}
			resource := preparationResource(d.HostID, entry.ID)
			held := d.Resources[resource]
			key := entry.ID + "\x00" + held.RequestKey
			r, found := d.Preparations[key]
			if !found || r.Generation != old || r.Instance != entry.ID || r.Profile.ImageID != entry.ImageID || r.State == PreparationPrepared {
				return ErrNotOwner
			}
			if r.State != "intent" && r.ErrorCode != "CONTAINER_NOT_OBSERVED_AFTER_INTENT" && r.ErrorCode != "CONTAINER_RESULT_UNKNOWN" && r.ErrorCode != retiringDelayed {
				return ErrPreparationRecoveryRequired
			}
			c, exists, err := a.engine.inspectContainer(ctx, r.ContainerName)
			if err != nil {
				return err
			}
			if !exists && (r.ErrorCode != retiringDelayed || !validHexID(r.ContainerID)) {
				return errDelayedCreate
			}
			if exists {
				if !a.matchesRevokedCreate(c, r, d.HostID) {
					return ErrPreparationRecoveryRequired
				}
				// Record the exact Docker ID before non-forced removal. A crash in this
				// window is recoverable only if both the name and that ID are gone.
				r.State, r.ErrorCode, r.ContainerID = PreparationUnknown, retiringDelayed, c.ID
				d.Preparations[key] = r
				if err = writeState(a.store.path, d); err != nil {
					return err
				}
				if err = a.engine.removeContainer(ctx, c.ID); err != nil {
					return err
				}
				if _, exists, err = a.engine.inspectContainer(ctx, r.ContainerName); err != nil || exists {
					return ErrActivationUnresolved
				}
			}
			checker, ok := a.engine.(interface {
				delayedIDAbsent(context.Context, string) bool
			})
			if !ok || !checker.delayedIDAbsent(ctx, r.ContainerID) {
				return ErrActivationUnresolved
			}
			delete(d.Preparations, key)
			delete(d.Resources, resource)
			delete(d.ReconciliationRequired, resource)
			held.State = "released"
			d.Requests[key] = held
			d.MaxGeneration[entry.ID] = next
			for k, v := range d.Resources {
				if v.Instance == entry.ID && v.Generation < next {
					d.ReconciliationRequired[k] = true
				}
			}
			if err = validateState(d); err != nil {
				return err
			}
			return writeState(a.store.path, d)
		})
	})
}

func (engine *UnixDockerEngine) delayedIDAbsent(ctx context.Context, id string) bool {
	if !validHexID(id) {
		return false
	}
	var c dockerContainer
	status, err := engine.call(ctx, http.MethodGet, "/containers/"+id+"/json", nil, &c)
	return err == nil && status == http.StatusNotFound
}

func (a *Activator) matchesRevokedCreate(c dockerContainer, r containerPreparation, host string) bool {
	if resolved, err := a.preparer.resolved(r); err == nil {
		return safePreparedContainer(c, resolved, host)
	}
	// Uninstall erases old runtime credentials. For disposal only, mask that
	// single revoked identity value in the inspected copy. No other environment
	// value, label, container constraint, image or operation may differ.
	key := "TP_PLUGIN_RUNTIME_TOKEN="
	placeholder := key + secretPrefix + fmt.Sprintf("identity/%d", r.Generation)
	count := 0
	for _, item := range r.Profile.Env {
		if item == placeholder {
			count++
		}
	}
	if count != 1 || a.preparer.secrets == nil {
		return false
	}
	secrets := a.preparer.secrets
	secrets.mu.Lock()
	data, err := secrets.read()
	secrets.mu.Unlock()
	if err != nil {
		return false
	}
	if _, exists := data[r.Instance][fmt.Sprintf("identity/%d", r.Generation)]; exists {
		return false
	}
	c.Config.Env = append([]string(nil), c.Config.Env...)
	seen := 0
	for i, item := range c.Config.Env {
		if strings.HasPrefix(item, key) && len(item) > len(key) {
			seen++
			c.Config.Env[i] = placeholder
		}
	}
	return seen == 1 && safePreparedContainer(c, r, host)
}
