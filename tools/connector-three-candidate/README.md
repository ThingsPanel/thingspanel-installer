# Review-only: three approved connectors, immutable archives and unsigned catalog staging

Draft proposal, not a release, production catalog or signing workflow. Adds Broadlink SP3S/RM4 mini telemetry 1.1.0 (NOT IR/RF control), Meross 1.0.0, MySensors 1.1.0 only. All three independently published and exercised on real stock CE 1.4.10 with synthetic fixtures; MySensors upgrade preserved existing binding and history. No physical hardware or ARM runtime. Existing 98 entries in v1.6.11 plugin-connectors-v1.0.15 must remain identical; official release commit 18fa2778ebb1137bb839904a8566fcf566e0d480.

Exact approved GHCR indexes, architecture-specific child manifests, configs and all compressed layers preserved; classic image ID is config, containerd is child manifest. The previous six archive set was independently reconstructed byte-for-byte in CI https://github.com/ThingsPanel/thingspanel-connector-broadlink-local/actions/runs/52404350114 and loaded using isolated Docker classic plus separate containerd. See import-evidence-52404350114.txt from artifact 18095363135; ZIP SHA256 cbc066b40f99ad5b9faf16ef23bcbd2fc442a1ae71e89cac2feaaee144c97043. Both arch metadata imports pass on AMD64; not ARM runtime, not new signed-catalog activation. The previous Broadlink 1.0.0 archive pair is superseded by the exact approved 1.1.0 pair. Meross/MySensors four prior archives and pins stay unchanged. Replacement-only run https://github.com/ThingsPanel/thingspanel-connector-broadlink-local/actions/runs/52416020263 separately reconstructed and imported two new exact archives; see import-evidence-52416020263.txt (artifact 18098364778, SHA256 9975d841ebfc6091c5d5b01b921cfabb5569c84dd68c4b18217dc583748a6a02).

## Reproduce review locally

Python3, curl, OpenSSL; run from this candidate directory. No signing, production mutation, registry push, or key required.

    python3 test_baseline_pins.py
    python3 test_scope.py
    python3 fetch_baseline.py
    python3 test_baseline_pins.py
    python3 fetch_pack.py

First tests pin 196 old archive assets, six new image pins and reject collisions. fetch_baseline verifies exact current installer tracked catalogs against official release metadata, downloaded signed catalogs via existing installer helper and tracked public trust key, both Agent files. Second tests verify every actual signed baseline and inventory. fetch_pack anonymous GHCR pull, exact pinned source and full archive byte-lock verification. Local generated files are ignored; do not commit them.

Env scopes are mandatory: exact RFC1918 IPv4 allowlists for Broadlink/Meross (narrower than source), no CIDR/wildcard/default destinations, Broadlink switch control hard fixed false; MySensors exact prefix and 0–254 node-child channels, single authorized host:port tcp/ssl broker. MySensors image does not itself reject a public tcp broker; operator must use isolated private LAN/firewall, verified TLS for SSL, dedicated read-only broker ACL and tenant-separated source; no platform broker or shared credentials.

## Actual maintainer release only
1. Ensure the latest official baseline remains current; regenerate against the new signature-verified baseline if it has changed, never overwrite newer versions.
2. Copy/download all 196 original image archives, using existing official asset names (ha/http aliases preserved), to a separate directory. Carry forward both verified Agent binaries. Staging refuses a missing/modified old archive and tests each SHA256 against actual signed catalogs and release metadata; all 196 current retained archives were verified against the signed catalog and release metadata, and new exact current release staging requires all 196 local SHA checks. New six archive verification is independent.
3. From the intended actual immutable installer commit choose a unique new release tag and version >1.6.11, use an empty staging directory outside the checkout.

    python3 prepare_catalog.py --installer-commit "$(git rev-parse HEAD)" --version <new-version> --release-tag <new-unique-tag> --published-at "$(date +%s)" --existing-archives /path/to/verified/old-archives --out /path/to/empty/staging

Four unsigned catalogs, 101 unique entries each; existing 98 entries byte-equivalent as data and unchanged Agent hash. Exact image archive/source safety checks use installer helpers. No signatures or workflows included. No output into installer checkout.
4. Maintainer controlled release process still requires verification of new signed staging catalog and activation in isolation, official trusted signing workflow, immutable actual commit/tag/version, and serving every old/new archive and Agent asset. This draft includes no keys or official signatures. Never sign stale baseline or copy unsigned preview into production.

## Additional retained archive proof
All 190 previous public release archives (1,083,757,568 bytes) were downloaded and independently SHA256/size-verified against the existing signed catalog/release lock on 2026-12-29. See `retained-verification.json`. The exact draft revision 89503220a7b1f9b9f2988cfbd07a55804b7c281d emitted four 98-entry **unsigned review-only** catalogs; `exact-pr-preview-summary.json` records hashes, and all 95 then-original entries compared exactly as data. These are historical v111 evidence, not a current v112 preview. This is reproducible proof, not an approved new release. `python3 verify_retained.py --output-dir /path/outside/checkout` rechecks the baseline-pinned 196 public archives locally, reusing any locally retained matching files; it never signs or uploads. Keep generated archives and results out of the working tree when using the script.

Broadlink 1.1.0 supports old SP3S-US/EU relay state and instantaneous power plus RM4 mini 0x51DA temperature/humidity cable telemetry only, distinct owner-approved private IPs, no IR/RF. Mixed-site stock CE old-binding upgrade plus RM4 independent access and history verified in run52412442964; installed control fixed false. The runtime image build source is b9d5629a56485f6e8827e34c68d51ea73efb4648; catalog template is pinned separately to the merged documented metadata commit 41f54b55367d80935f9fc971d56bf48d098f3e60. Runtime source identical, no old tag overwrite. To refresh only changed local Broadlink artifacts run `python3 fetch_pack.py --only broadlink-local`; retain/validate existing four Meross/MySensors archives via expected-lock and official staging checker. Do not reuse old Broadlink archives.

New signed baseline v1.0.12 (release commit c32e345158782c95eb8b376a9e9e23c24f2bba13, Pages merge cbaa35599f599a16648f22e0e529fbec76264425) adds exactly powerwall-local and e3dc-rscp-local. The candidate preserves their entries and all previous entries; all 190 v111 archive asset metadata SHA/size pairs and both Agent assets were independently compared unchanged, four new v112 archives pinned. Existing 194 archive bytes still must be locally verified by the maintainer at stage. The original P041/P011 signing workflow is exact scope and cannot sign this candidate: new reviewed draft-specific scoped gate + independent receipt are required; do not reuse old release authorization or receipt.

## V113 baseline supersedes V112
At 11:42 China time, four live default signed catalogs exactly matched v113 (1.6.9), Modbus 1.0.4, 97 entries. Public release 501755422 asset metadata preserved other 192 image archives and both agents. Two new Modbus archives verified downloaded SHA/size. Existing v112 proof is historical. New preview must preserve Modbus 1.0.4 and every retained row. Reuse six previously verified candidate archives; no signer invocation or publication. A maintainer must use independent next-release reviewed signer scope/tag and verify current live default again before any signing.

## v114 transition (2026-12-29 12:38 CST)
Four live default signed catalogs now match public v114 (1.6.10/98 connectors); only energy-data and pleos-cloud differ from v113. This review adds exactly the original three candidates without changing those rows. No signing or default activation.

## v115 transition (2026-12-29 15:00 CST)
Four live default catalogs now match public v115 (1.6.11, 98 connectors). Only DALI-2 1.1.0 archives changed, both exact hashes rechecked. The review preserves all 98 rows and both agents; previous v114 preview is historical. No signing or publication.
