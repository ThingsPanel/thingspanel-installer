# Prepare a single Modbus 1.0.3 catalog replacement (unsigned)

This helper is for the reviewed Modbus read-response validation candidate only.
It proposes a new `plugin-connectors-v1.0.5` release / catalog `1.6.1` from the
published `plugin-connectors-v1.0.4` / catalog `1.6.0` (release ID 500216035).
The previously published release and default Pages catalogs are not changed.
Do **not** dispatch the historical `modbus-plugin-candidate.yml`: it builds the
old two-/three-entry catalog, not the complete 95-entry catalog.

## Required inputs and initial check

- Official installer checkout containing the unchanged four v1.0.4 signed
  files under `plugins/connectors/`, and the existing official public trust
  root. The reviewed lock records the exact 200 assets of the previous public
  release, the four catalog/signature digests and the Agent digests.
- The two actual Modbus 1.0.3 archives, built from exact reviewed source
  `ThingsPanel/modbus-protocol-plugin@2560f280092d5331394ffb235a2736a0e50304d2`.
  Use the **same bytes** as the reviewed candidate/test artifact; do not rebuild
  and silently substitute an image after the test. Both architecture archives
  must include Docker/OCI metadata and the verified managed runtime entrypoint
  `/app/tp-plugin-modbus`, non-root user `65534:65534`.
- The original 188 other image archives and two Agent binaries from the
  verified previous release. The output will be four unsigned catalogs only;
  combined with the 192 inputs and eventual four signatures, the new release
  has exactly 200 assets, not a truncated or additive catalog.

On a POSIX shell in the installer checkout, obtain the existing **public** root
and independently check the official signed baseline:

```sh
stage="$(mktemp -d)"
python3 -c 'import sys; sys.path.insert(0,"config/native"); import update; sys.stdout.buffer.write(update.PLUGIN_TRUST_PEM)' > "$stage/root.pem"
python3 tools/replace_modbus_v103_catalog.py check-baseline --trust-root "$stage/root.pem"
```

## Artifact review and preparation

The reviewed candidate lock now pins both exact actual archives. A maintainer
must review these actual receipts before dispatch; confirm the official build/test
workflow path, exact run ID, attempt, head SHA and artifact name; verify the
build used the exact Modbus source, and that the AMD64 archive is the one tested
by the dedicated stock platform harness. Require the appropriate ARM64 build
verification separately. Do not infer platform/physical-device acceptance from
a build or from this catalog helper.

The reviewed `candidate_images.amd64` and `candidate_images.arm64` in
`packaging/modbus-v103-replacement-lock.json` record those reviewed receipts:
`source_commit`, `release_asset` (the matching `modbus-image-linux-ARCH.tar`),
`repo_tag` (candidate metadata's tag), `image_id` (Docker config digest),
`manifest_id` (OCI manifest digest), `image_archive_sha256` and
`image_archive_size` (candidate metadata's archive SHA/size); plus
`artifact` with `repository`, `workflow_path`, `run_id`, `run_attempt`,
`head_sha`, `name`, numeric artifact `id`, outer ZIP SHA, metadata SHA and
acceptance artifact ID/name/ZIP SHA and acceptance file SHA. The aggregate
review receipt SHA is also pinned. The two candidate image IDs must be distinct. All
candidate source and release identity values are fixed by this helper.
The artifact information is a reviewed reference: this offline utility verifies
the actual archive bytes and image metadata, not the external run's authority.

In a fresh staging directory download immutable previous **public** archives and
Agents and replace only the two local Modbus archive copies with the exact
reviewed candidate artifact files. No previous release mutation is needed:

```sh
mkdir "$stage/images" "$stage/previous-modbus"
gh release download plugin-connectors-v1.0.4 --repo ThingsPanel/thingspanel-installer \
  --pattern '*-image-linux-*.tar' --pattern 'tp-agent-linux-*' --dir "$stage/images"
for arch in amd64 arm64; do
  mv "$stage/images/modbus-image-linux-$arch.tar" "$stage/previous-modbus/"
done
# Set these two paths to the actual independently verified artifact files.
cp "$verified_amd64_archive" "$stage/images/modbus-image-linux-amd64.tar"
cp "$verified_arm64_archive" "$stage/images/modbus-image-linux-arm64.tar"
python3 tools/replace_modbus_v103_catalog.py build \
  --images "$stage/images" --out "$stage/unsigned" \
  --trust-root "$stage/root.pem" --revision "$(git rev-parse HEAD)"
python3 tools/replace_modbus_v103_catalog.py verify-unsigned \
  --images "$stage/images" --out "$stage/unsigned" \
  --trust-root "$stage/root.pem" --revision "$(git rev-parse HEAD)"
```

The builder verifies the original catalog signatures via the existing official
read verifier and original public trust root; all retained archives and Agents
are checked against original public digest/size pins. It checks the two
candidate archives independently, keeps the Docker config ID in classic
catalogs and OCI manifest ID in containerd catalogs, preserves all 94 other
plugin entries and ordering exactly, and keeps the Modbus runtime/credential/
network contract unchanged. It changes only the reviewed version/source/image
metadata plus the catalog version/release/time envelope. Original expiration
and Agent digests remain unchanged. Anything missing, modified, duplicated,
wrong architecture or unexpected causes a hard failure.

Signing with the existing isolated official signer, staging an exact new
unpublished draft, approval/publication, dedicated stock signed-image
installation/synthetic telemetry verification and default Pages activation
are separate operations outside this helper. None of them is invoked by it.

## Proposed isolated official draft-only signing stage

The separately reviewable workflow `.github/workflows/modbus-v103-draft-signing.yml`
uses the same pinned Actions revisions and existing official signing key as
`tp819-v104-connectors.yml`. It has no publish/activation operation, no Pages
permission or environment, and no new key or cross-repository token. The
committed lock must first contain both successfully reviewed actual workflow
artifact receipts (an empty/incomplete lock fails closed). Review the source/test
acceptance, lock and workflow separately before making any remote changes.

1. A maintainer retrieves the two authenticated candidate workflow artifacts
   and verifies exact source/run attempt, SHA, size and container metadata.
   These tar files must not be rebuilt or repacked. Put the exact archive bytes
   under their expected release names in a new local directory.
2. After the reviewed lock and workflow are merged to the official installer
   main, obtain its exact reviewed SHA. A maintainer creates an explicitly
   authorized *new* draft for `plugin-connectors-v1.0.5` targeted to this SHA,
   records its numeric release ID and stages **only** the two verified Modbus
   archives. Read back both remote digests/sizes. No earlier release or tag is
   overwritten; no public release creation or default Pages activation.
3. Only when this exact scope is authorized, a maintainer can dispatch the
   approved workflow on main with the exact draft ID and tag:

   ```sh
   gh workflow run modbus-v103-draft-signing.yml --repo ThingsPanel/thingspanel-installer \
     --ref main -f authorized_release_tag=plugin-connectors-v1.0.5 \
     -f authorized_draft_release_id="$approved_numeric_draft_id"
   ```

   No cross-repository secret is needed: the approved candidate archives are
   already the two assets of that same-repository unpublished draft. The
   prepare job is GET-only, but GitHub requires contents:write for draft
   visibility. It checks the exact numeric prior public release, all 200
   previous asset metadata, exact new unpublished draft ID/tag/target, and
   downloads the 188 retained archives, both original Agents and both exact
   new archives by numeric asset IDs. Every byte is checked against the
   reviewed pins. The prepare job creates the four candidate catalogs and
   transfers the checked inputs by workflow artifact.
4. The read-only sign job downloads only the unsigned catalog artifact;
   independently regenerates expected catalog bytes from the reviewed lock
   and verified old signed catalogs; then invokes the existing official
   isolated signer. The key is confined to the same temporary-file pattern
   as the existing official workflow (not exposed as an artifact or to
   preparation/staging). It verifies all four signatures against the existing
   stock public root.
5. The final staging job rechecks every local byte, four signatures, all
   200 expected assets and the exact target's draft state. Only missing assets
   are uploaded via the exact numeric approved draft endpoint; any conflicting
   or extra asset fails. The completed draft is verified against the exact
   200 asset names/digests/sizes, still unpublished. No asset is clobbered or
   deleted. If there is a partial staging failure, inspect the exact remote
   state and get a separately reviewed recovery; do not recreate an existing
   draft or blindly overwrite assets. An exact inventory preflight intentionally
   requires the initial draft to contain only the two new candidate archives.

No key access, signing, remote upload, release creation, publication or activation
is performed by the offline builder/tests. Publication and stock signed-catalog
installation/synthetic telemetry acceptance remain separate explicit gates.

**Operator freeze:** Between draft creation, signing and staging, freeze
other administrator edits to that exact draft/target. GitHub does not provide
an atomic draft-state-and-upload primitive; stage checks draft state before
every upload and verifies the final state/inventory, but a concurrent external
publication can race any API sequence. Do not publish, rename, edit, delete,
or add assets while this workflow runs. Publication is a separately reviewed
operation after successful staging and exact receipt readback.

**Actual review scope:** AMD64 run 52248865542/attempt 1 passed stock Linux
platform synthetic rejection/recovery (four malformed frames); ARM64 run
52249490502/attempt 1 passed native source/build/OCI/classic/reload only.
No ARM stock-platform run, real hardware, production signing, release, or Pages
activation has yet been performed. See the lock for exact evidence hashes.
The managed-only Docker save `repositories` mapping in both authentic archives
was reviewed: it must name exactly the expected repository/tag and last layer
already verified in both manifests; ordinary Service connectors retain the
original strict member policy. No candidate archive is repacked.
