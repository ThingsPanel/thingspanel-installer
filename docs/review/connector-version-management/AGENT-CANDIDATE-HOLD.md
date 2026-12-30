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
