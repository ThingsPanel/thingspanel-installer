# Agent version management: consolidated review-only handoff (HOLD)

This is a **review artifact, not a production patch or a release request**. No build, deployment, Agent update, default catalog selection, market publication, activation, migration, rollback, workflow or signing change is intended. The existing installer production overlay `packaging/connector-agent.patch`, `packaging/connector-agent/`, pinned Agent source, default pointers and updater helper files remain byte-identical. Do not change the production overlay to this patch, apply it to a live Agent, or include it in a published binary.

## What is in the single patch

`agent-candidate.review.patch` SHA-256 `f57834880073849baaf16e20726781306064d8df8711dfe204d75c4e7fb78310` is the exact Git full-index diff containing 18 Agent-only source/test/docs paths, from the actual stock effective source to final review candidate. It contains the following already tested local developments, no duplicate copies elsewhere:

- `e6906b8aa1e7790179b034a518dff5c588338aea`: negotiated exact signed entry selection, durable selected preparation proof, old legacy profile behavior unchanged.
- `90366507bbff1aab5a380eda0deae712f916e817`: read-only selected generation reservation and recheck; no old lease/container/identity/secret mutation by reservation.
- `6d999d907b2b36a554ab6b8991ef59c80b808c42`: private retained evidence cache interoperability; verifies original signature, raw signed-entry digest and separately canonical Python metadata digest. Native architecture enforced, no installation path.
- `3a6dcd51c57ee99f7adfc9656c03b0124f9713e4`: **negative acceptance tests + owner integration design only**, no new production resolver. Existing Agent ledger lacks authenticated tenant and original acceptance time.

The Python review selector/cache is a separate companion; do not duplicate those source files in this patch. The exact candidate's included HOLD documents specify negotiated contracts and fixture methods. No customer data, real credentials, signed archives, runtime logs, keys or binaries in this review artifact.

## Exact source reproduction (disposable clone only)

Observed base installer main `3376769b3d7430874d65eaa0dc1fb2531dfcedb9`, tree `dd0b3b5c2d7794d08154cd65dddac3308eb9c75c`. Its unmodified official overlay SHA-256 is `1b8c8a1f3124d1cfd1b6cab4824e2ba895ac67d3bb830fb3de906b43ec9829d5`.

Reproduced using actual pinned commit from an authorized local source clone, not a reconstructed source archive. In a fresh disposable source clone, with `REVIEW` pointing to checkout of this review branch:

```bash
set -euo pipefail
git checkout --detach 1f2f5a96cf5617b468460634e0616d25e8fecafc
test -z "$(git status --porcelain)"
test "$(git rev-parse HEAD^{tree})" = e02f4d4395adcacc53becf0e8c6d49f33dd07820
# Recreate currently official effective source exactly as the existing build does.
git apply --check --unidiff-zero "$REVIEW/packaging/connector-agent.patch"
git apply --unidiff-zero "$REVIEW/packaging/connector-agent.patch"
cp "$REVIEW"/packaging/connector-agent/signed_image*.go agent/
git add -- agent
stocktree=$(git write-tree)
test "$stocktree" = b48994baf2c78e206a92f7ba895233995d3d2aa2
test "$(git rev-parse "$stocktree:agent")" = 1d040e716defabccafefc140b38839da54b0ecdd
# Review artifact only; no build.
P="$REVIEW/docs/review/connector-version-management/agent-candidate.review.patch"
git apply --check --index "$P"
git apply --index "$P"
finaltree=$(git write-tree)
test "$finaltree" = 2f47e39e6ec1837b1f0b87b9836172af00d45680
test "$(git rev-parse "$finaltree:agent")" = 1e7f7a82c183978a6fb20bb8e280831b18df3639
git diff --exit-code
```

Actual reproduction PASS. Effective baseline local checkpoint `d1942ff089943587c456cd7d05186a030c4a54d6` tree `b48994baf2c78e206a92f7ba895233995d3d2aa2`; final full/Agent trees as above exactly match the separately tested final local candidate. Reproduction log SHA-256 `9ab223907fc9f7796dd944551944498fedb346911bba3ce0a14013ffac56a5eb`. First shell formatting-only tree-print error was corrected in Bash without changes to source/patch; no binary was built in this handoff. The review patch is stored byte-for-byte in Git: normal unified-diff context lines can contain one leading context space on otherwise blank lines (outer `git diff --check` may flag this). Do not trim or normalize the patch; `git diff --check b48994baf2c78e206a92f7ba895233995d3d2aa2 2f47e39e6ec1837b1f0b87b9836172af00d45680 -- agent` in the disposable reproduced checkout checks the actual candidate source diff and passed.

## Verified local test receipts (previous exact checkpoints)

No new product or platform test, no CI, no real Docker operation and no hardware claim in this handoff. Earlier isolated Linux tests used no network/socket, real public v117/v118/v119 signatures/archives for the retained evidence cases, synthetic owner/Agent transport and expected real-Docker test skips. The final negative test checkpoint changes tests/docs only.

| Checkpoint and result | Evidence SHA-256 |
| --- | --- |
| e6906b8 selected Linux tests PASS | 3c33432d6b8beae0748f98ce7610598aaf78fd2ebc493ed02eee0b5f8b3e8b8f |
| e6906b8 full ARM64 53 PASS / 8 expected SKIP | 00edd2ef243796d6d1dbcf08e0d9067b1bcd6060edb81059e85a85d6719157a6 |
| 9036650 full ARM64 55 PASS / 11 expected SKIP | ae6bf639feb4832431065b6109c26ad07c3a822b96dfb3388adff16cffef417f |
| 9036650 vet/module/build evidence | 75d021423588a8b32dd0cdeb43369cc016b3e737c1587dd6d94d506b617df419 |
| 6d999d9 native ARM64 bridge proof | f5c419f61315470358ef72238b70d95550c65327ed2b9f0a3ddae89ec91347f6 |
| 6d999d9 native AMD64 bridge proof | 2466d18a901e46ea6c107605a4e27e08ffea2e043e900594a574f8b6d94d24b1 |
| 6d999d9 full ARM64 62 PASS / 8 expected SKIP | 74823e38bc57b16d75c4ad4fc358d8ca7881cdb145df64bd60a97941e4328d6a |
| 6d999d9 full AMD64 62 PASS / 8 expected SKIP | 7c7e235df11826f1f071f7a45064a4a59435ba8d4e20a093d31727cd73fbab05 |
| 6d999d9 dual arch vet/module/build evidence | b4537ed75f533f993f371954de47e42a793b8e5b0587577de7e27fb3e50696bd |
| 3a6dcd5 ARM64 3 targeted PASS (2 new negative + existing fence) | e46cdd4c3ac3a38c727b9543c97f6a4aaa27a59c71def5134ae6dd5e26346c48 |
| 3a6dcd5 AMD64 3 targeted PASS (2 new negative + existing fence) | 406f6512302c1ecd9492dce6731194ec63eefbb10384c3a240ac85d16d8a9c28 |

All above have zero failures on their final described runs; initial fixture/architecture setup failures are retained separately, not presented as product successes. Raw fixture expected-proof list SHA-256 `3506e4a1bcf1723c8ade578fc3b1f0c4a19d681ed25267483953888b9b2355d9`.

## Owner integration gate — why still HOLD

Do not infer authenticated tenant or original signed-generation acceptance from the current Agent local ledger, current lease timeout, grant ID, selected proof alone, or filesystem timestamp. CE must issue or make retrievable an authenticated immutable accepted receipt: actual tenant/host/instance/service/gen/request/operation identity, original exact signed selection (release/catalog/raw entry/arch/store/plugin/version/image/archive), distinct canonical retention digest, actual acceptance timestamp inside the signed validity interval, and local preparation/activation receipt linkage. Scope/authenticate independently, verify against precise current local state in existing activation → state lock order, reject stale/revoked/foreign/malformed/mismatch, never mint legacy receipt. Expired proof can support readback evidence only for an already accepted matching generation, never new install/prepare/rollback.

Still required: coordinated CE/Agent receipt authentication and release approval pin source, explicit user version selection, generation-bound configuration/identity staging, atomic transition and reconciliation/rollback design, actual platform/installer acceptance on official ThingsPanel, and normal review approval. Existing live signed versions stay unchanged. The draft/review artifact itself is not evidence of a working installation or publishable new version.

## Supplement: exact current selected activation observation (HOLD)
This is an **additional review-only source patch**, not an Agent wire route
or new installer feature. The previous consolidated patch is unchanged.
After reproducing its exact final tree, apply only
`agent-current-selection-observation.review.patch` SHA-256
`6939b3534cf44326f35f6578713aa3bdbc0cd52c13ceb65140f564e4d37f438a`.
Source checkpoint `851db18ee31d9ddd937ac108acd3056f494211cb`, parent
`3a6dcd51c57ee99f7adfc9656c03b0124f9713e4`; only two internal Agent
source/test files and one HOLD document. The exact original review
patch SHA remains `f57834880073849baaf16e20726781306064d8df8711dfe204d75c4e7fb78310`.

Additional disposable source reproduction (after the previous block):

```bash
test "$(git write-tree)" = 2f47e39e6ec1837b1f0b87b9836172af00d45680
P="$REVIEW/docs/review/connector-version-management/agent-current-selection-observation.review.patch"
git apply --check --index "$P"
git apply --index "$P"
test "$(git write-tree)" = 9b641bc3607dd292b633ea4ea486ae963d23c0c3
test "$(git rev-parse "$(git write-tree):agent")" = 2c3c74f8cb05fbbba664859a7ff5e256f3426eba
git diff --exit-code
```

The method reads exact current host/instance/generation/request/grant,
persisted selected proof, prepared payload and container/resource identity
under existing prepare → activation → state lock ordering. Legacy absence of
signed proof refuses even when the rest of the ledger is consistent. It
creates no acceptance timestamp, tenant credential, external route,
historical receipt or retained readback authority. No Docker access or
mutation by the observation. Existing stock CE v1.4.9
`internal/plugininstall/reconcile.go:137–212` performs activate, register,
health before enabled state; the current save error is ignored. Existing
status/MaintainedAt cannot authorize historical receipt. Future coordinated
CE selected-path transaction must bind independently authenticated owner,
host, operation and exact observation, recheck scope, commit receipt and
enabled state under checked generation CAS with trusted acceptance time.
No legacy backfill or fabricated old receipt.

Focused `TestCurrentSelectionObservationOnlyExactPreparedGrant` PASS
against existing synthetic selected lifecycle transport, refuses wrong
scope/proof/expiry and in-memory legacy negative; no changes to actual
ledger, secret or mock-engine operations. Local Linux ARM64 native
test-log SHA-256
`9a7640a16566ecaa956b600bbf5d5db2335ece4f32a324b48f27755f20b832af`;
Linux AMD64 **emulated** executable log SHA-256
`03e4b7f4fd72268c1b0c9cac4571ee27085ebbac7f2f4cf51c2fbd42d9ec648f`.
Both executed in cached Alpine3.21 disposable read-only network-none
container with no host Docker socket mount. These are narrowly focused
synthetic tests, not native platform, wire endpoint or hardware acceptance.
No new official CI, installer overlay, default catalog, release or rollout.

## Supplement: existing authenticated status opt-in (HOLD)
After the current-observation supplement, apply the separate
`agent-current-selection-wire.review.patch` SHA-256
`f8458064e5be79fdf381442a5b18bd4c86d925e234e5a3b781884fee26b169f1`.
Previous consolidated and observation supplements remain byte-identical.
Source checkpoint `778428b7e706fbfb77102c6377faa09a40d81470`, parent
`851db18ee31d9ddd937ac108acd3056f494211cb`; five Agent source/test/doc
paths only. No production overlay or listener added in this review.

```bash
test "$(git write-tree)" = 9b641bc3607dd292b633ea4ea486ae963d23c0c3
P="$REVIEW/docs/review/connector-version-management/agent-current-selection-wire.review.patch"
git apply --check --index "$P"
git apply --index "$P"
test "$(git write-tree)" = 4394b247b4f4bbf842e72d9328faa69262c8f2d9
test "$(git rev-parse "$(git write-tree):agent")" = dc01e0b56bf57bfa7506318ea3c26d597579e730
git diff --exit-code
```

Exact supplementary reproduction PASS (log SHA-256
`18598d8ae4f9616da87c30d0eeaa40d83ed50d7806e1ed1c578f43b3c829f12b`).
The candidate adds only opt-in to existing authenticated Unix-socket
POST /v1/status; stock socket 0600 and host-level constant-time bearer
unchanged, no public path or listener. Explicit capability
current-selection-observation-v1 plus exact host/instance/generation/
request/grant and full signed proof. Success typed response includes
current exact proof, container and preparation/identity digests only.
Legacy status retains its ordinary response. Wrong/absent bearer,
non-POST, duplicate, case aliases, malformed, unknown, strict proof/
scope mismatch denied. No CE tenant, acceptance time, historical proof,
lease change or cross-process atomicity. CE remains responsible for
authenticated tenant/operation and durable CAS receipt plus enabled
commit, and independent historic lookup. No backfill or inferred legacy
receipt; this is a synthetic wire compatibility review only.

### Complete local Linux regression on 778428b
Native ARM64 and **emulated AMD64** test executables ran in disposable
cached Alpine3.21 read-only, network-none containers, no host Docker
socket mounted. Actual signed installer v117 catalog fixtures and
v117/v118/v119 private retained evidence fixtures were mounted read-only.
Both Agent package suites: 66 top-level PASS, 8 expected real-Docker
top-level SKIP, zero failures; existing real-Docker child skips remain
explicit. The cmd/tp-agent test compiled both architectures and
its real-Docker end-to-end test explicitly skipped for absent socket/
image/bin. No hardware, actual CE installation, deployment or public CI.

| Evidence | SHA-256 |
| --- | --- |
| ARM64 full PASS | 67ae3d3b91a34ebfafabb920ed56e4be676bba64e566baa3544f6828048aefb8 |
| AMD64 emulated full PASS | 9381db0077c72f9eba7e0291daa43a1bdd9747e8e2eb4d6777cd007a0375b438 |
| ARM64 cmd expected E2E skip | 7b2baa2bdb3d408eefeabff0ccefd4d8870304829a60a07227834e7d5ee6c49c |
| AMD64 cmd expected E2E skip | 552ec9614d8e08d10e43b5e38b97aa5abdeda768b6aeb6c8e28b081e537b91d5 |
| ARM64 focused wire PASS | 82b9f19fc35fb5fbcc259ece41813e6e9fc92fe3246a5d2570cae1d836a78872 |
| AMD64 emulated focused wire PASS | c3b31da5ccbbad1053b0677e37df93c16fd8f0c8b3ac4890c5e32d947a7e2d54 |

## Supplement: actual cross-process local Unix observer interop (HOLD)
After applying the previous wire supplement, apply only the additional
test/doc patch `agent-current-selection-interop.review.patch`, SHA-256
`c17fc0af8ccc701eeb031d9a35653402c4e43c5cac145b3f19f435599ea3d067`.
Previous three patches remain byte-identical. Agent test-only checkpoint
`784c94bd0706040e65d2feb8fdd29701d9d94b92`, parent exact wire checkpoint
`778428b7e706fbfb77102c6377faa09a40d81470`. No production code change.

```bash
test "$(git write-tree)" = 4394b247b4f4bbf842e72d9328faa69262c8f2d9
P="$REVIEW/docs/review/connector-version-management/agent-current-selection-interop.review.patch"
git apply --check --index "$P"
git apply --index "$P"
test "$(git write-tree)" = 5bd8cdac566e4a6cd2e007f45ac3be5101dda2df
test "$(git rev-parse "$(git write-tree):agent")" = a72aa7aafb16b0f6a64dccc9c978ca5caeae610a
git diff --exit-code
```

Actual native ARM64 Linux two distinct test processes in cached Alpine3.21,
network-none, read-only, temporary private tmpfs, no host Docker socket.
Agent actual Service.Handler serves two Unix sockets (0600) in a 0700
directory; selected state verified synthetic prepare/grant/activate, and
separate genuine legacy prepare/grant/activate lacking persisted selected
proof. Synthetic random bearer file0600; only local test fixture. Actual
CE typed Unix observer source 39c338212a851428ff884d7cc607b477b067b578,
CE test-only source checkpoint b7cd20e1b153db0d4a5acb865a7cf7f87137946e
(separate CE review lane; no CE source included here). Exact selected
scope/proof/response equals actual Agent local observation. Wrong bearer
rejected by Agent; missing token denied by CE client before wire. Wrong
host/request/grant/generation/proof and genuine legacy without selection
denied. Original selected observation unchanged after denials. Agent
compared both instances' state, activation, secret bytes and fake-engine
operations unchanged. Both processes exited zero; private container and
temporary sockets removed. No credential or fixture payload in log.

Combined sanitized transcript SHA-256
`6623b715697dfdc7ced9cbc702382b6787c758d9c3232a4f8cd0b5ca3988f8b6`.
Exact local Agent ARM64 test binary SHA-256
`dd6e12bc968deb77d209447f54eda6712aa8b14a172d94a8caeffe2a86ce6824`;
CE ARM64 test binary SHA-256
`ef44ee0e87bc11335f67511a49133ab3aa365c05638c74c5d3c1ba76d22ff1a4`.
These test binaries and payloads are NOT included or uploaded.
Opt-in fixture skipped by default; actual cross-process reproduction
requires separately reviewed CE test and disposable Linux container.
This proves observer wire compatibility, **not** live CE installation,
authenticated tenant/time receipt, historical readback, atomic transition,
real hardware or release readiness. Existing production overlay, default
installer and signed catalogs unchanged.

## Supplement: negative first-admission, scoped inventory, and Prepare intent-only readback (HOLD)
These four sequential review patches are **not** applied to the production Agent overlay. Root independently applied each patch with index validation to exact prior 784c94bd0706040e65d2feb8fdd29701d9d94b92, verified each resulting tree:

| Patch | SHA256 | Result tree |
| --- | --- | --- |
| agent-first-admission-negative.review.patch | a1650824da4f5a03695fcf1fe054c4c4a1048338e13de74d958045ab856a53d0 | e6ffafdd54961b8b02f20cc1c62efeef20b62950 |
| agent-isolated-inventory.review.patch | 6b9af2a0ecbdd3ecaf816ecf0af3cc3c09e16fa5b4d0288eca07054d90fcac93 | 74525df54061db25f30c818d83907fa55b827dd3 |
| agent-prepare-intent.review.patch | ab37c886e6f77d8f58879055df958a17a12e4648837500babd72aa13dbdf536e | c791381f135d9496a046c35b7609dbb668ff48b3 |
| agent-prepare-intent-wire.review.patch | 7324a71e091836ffcb70e661e534ea5ac62fcd7bcf4eb93da3f752486edd78cd | 211de4171e8d84964db93a767dd55fcaf5903eb9 |

Negative first admission rejects known history and fails closed even when the ledger is empty. The isolated inventory observes all declared disposable IDs (including stopped), exact scope before inspect, ambiguity and observed drift; no live socket or positive absence proof. A complete snapshot is not an authority to install.

Prepare intent-only record binds exact prior existing selected upgrade reservation, host/instance/op/target generation, proof/digest and opaque authority/identity references; persists through the existing Store's locked durable write, rejects duplicate or contradictory history. It does not authorize Prepare. Actual existing authenticated local Unix /v1/status opt-in prepare-operation-intent-readback-v1 returns only exact already-stored historical intent, even after supersession; malformed/mismatch/unauthorized denied; legacy unchanged, no execution or completion result. Native ARM64 and emulated AMD64 focused tests passed; prior current-observer tests and private socket handler tested with synthetic owned fixtures. No real hardware or host Docker scope.

Actual selected upgrade requires separately authenticated CE tenant, current operation and independently trusted receipt hash plus host scope and durable exclusion of old workers with a real effect completion/recovery contract. No first install from absence, no inferred old history, no positive runtime installation. Existing official Agent and default catalog remain unchanged. CE review-only PR330 contains independent staged effect gate evidence; do not equate the staged legacy Uninstall transaction with this selected Prepare intent. Actual cross-process matching CE client interop is separate and still pending here.

### Actual independent Prepare intent readback interop (historical metadata only)
Additional test-only patch agent-prepare-intent-interop.review.patch SHA256 2b5a49922611badf14bb38cb273cbd3aeb07029a58d9f2c4fe68d340c3482f69, parent exact be5f96296ffc1d4fc6ed46f3e3e05f7c57999c62, fixture f1a1bbf3489caced8740ae17a190f7d84e635338, independently applied to prior tree and exact resulting 8d2ac4efcf06fa95d0ad2fc15f523f1c27f386d9 verified. No runtime overlay change. Actual CE candidate 3389446bb4538e5015c2389972da146e9667739a, separate review-only PR330. Native ARM64 two independent processes cached Alpine3.21, network none, no host socket, actual private Unix Handler and CE reader. Fixture pre-created durable intent and trusted expected hash before query, then reservation superseded. Exact query equal to originally trusted expected metadata, wrong bearer/host/op/key/gen/proof/preparation/identity/authority denied. Agent verified state unchanged and zero mock engine/activation calls; exact cleanup. Combined sanitized transcript SHA256 23347ce79771275544980c3dcf4bd9625bba65827fad4737cd8d479072dbf933. Agent ARM64 binary hash 27654172c0aa3943f008bd5ac8c04bc4af2f9a4d097ba29b72e637b8278be6c4, CE ARM64 binary hash 91efeafbd519a26494ab7bd167678d5db27da48add2a732e981a852b332d4052; no binary or synthetic token/state published. No actual combined AMD64 claim.

The old statement that cross-process interop is pending is superseded only for this historical intent readback. It still does not demonstrate real authenticated CE tenant/authority persistence, live Prepare/Activate, successful effect, accepted history, first-install admission or upgrade/rollback. Do not merge or activate.

## Supplement: strict planning, causal checkpoint, first-birth negative witness and local host observation (HOLD)
Reviewed consecutive local-only patches after exact Agent fixture tree8d2ac4efcf06fa95d0ad2fc15f523f1c27f386d9. Root independently applied all five with index validation; exact resulting trees:
| Patch | SHA256 | Result tree |
| --- | --- | --- |
| agent-strict-prepare-observation.review.patch | 6105a0064c7549f9c4ea950d161ac2362b8b39a7f3fd1e3dd8bd971666ef1138 | d5e2e0e496d6c3686a473db0aebc14c7ae07b703 |
| agent-pure-prepare-plan.review.patch | 472c96337be2154cc3b1146171d12dbe5177c627852c50280e4cdbdd62df7726 | 6f8d0265e88dfed825739e83003faf0f9fc248d8 |
| agent-causal-checkpoint.review.patch | 756a0d07cb14236e14aa59779acbf8c5fa4b32925eed7ec037e97c88fbd44654 | 4d59f18968a14104143fc9d149ae103b63446b2a |
| agent-first-birth-witness.review.patch | a78c25e639e928e06e4a9e0585d35d378ea5a2316e9c9d6e0215c0d7847d52e9 | ac8712a68ba1faffb0773a2514d2742c3c8dd975 |
| agent-host-store-observation.review.patch | 17bf26f0ca28b21dfa7b952f3ac189125e9686b03751f5fe0865908ca19fde30 | cf56253ee429f1d4dc286cc35d6f532ef79f0e2e |

Native ARM64 and emulated AMD64 focused synthetic tests passed each candidate. Exact structural pre-Prepare inspection requires captured daemon create-response ID, exact complete baseline + resolved environment with no duplicates or extra keys, and required network alias. Pure selected plan uses exact signed proof and explicit secret-presence/stack/baseline refs; no secret writes or Docker call. Causal checkpoint uses existing durable Store for same-op attempt and independently verified response witness; synthetic verifier only, no authorization, actual create, completion, release or retry. New CE birth tuple aligned with first-birth negative helper; even exact synthetic witness and empty declared isolated scope returns ErrFirstHistoryUnverified. Independent host-store-only Unix opt-in reads actual host ID/schema, no daemon lineage or registration; state loss refuses lookup, same label on separate stores cannot prove identity. No actual Docker socket, host registration, first or upgrade install, operational effect or rights grant.

Root and CE PR330 now hold demonstrable durable database prerequisites. **The remaining boundary is real operator-authorized deployment plus daemon/state-lineage registration, complete current exclusive inventory and exact authenticated causal receipts.** Do not apply these patches to the production overlay, infer authority from labels or emptiness, bypass old-worker exclusion, or switch defaults. The displayed patch chain is review-only, not deployment code.
