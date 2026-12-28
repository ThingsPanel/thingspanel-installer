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

The committed starter lock deliberately has empty `candidate_images`. It
cannot produce a candidate catalog until a maintainer has verified the actual
candidate receipts and reviewed the lock update. Confirm the official build/test
workflow path, exact run ID, attempt, head SHA and artifact name; verify the
build used the exact Modbus source, and that the AMD64 archive is the one tested
by the dedicated stock platform harness. Require the appropriate ARM64 build
verification separately. Do not infer platform/physical-device acceptance from
a build or from this catalog helper.

Populate **only** `candidate_images.amd64` and `candidate_images.arm64` in
`packaging/modbus-v103-replacement-lock.json` from those reviewed receipts:
`source_commit`, `release_asset` (the matching `modbus-image-linux-ARCH.tar`),
`repo_tag` (candidate metadata's tag), `image_id` (Docker config digest),
`manifest_id` (OCI manifest digest), `image_archive_sha256` and
`image_archive_size` (candidate metadata's archive SHA/size); plus
`artifact` with `repository`, `workflow_path`, `run_id`, `run_attempt`,
`head_sha`, and `name`. The two candidate IDs must be distinct. All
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
