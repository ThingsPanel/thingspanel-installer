# P001 1.0.1 unsigned packager preflight (maintainer draft only)

This is a **read-only review tool**, not a catalog builder, installer activation, publishing workflow, formal release, release tag or signing step. It accepts only P001 http-poll 1.0.1 with the specifically reviewed Git commit, source template and both archive bytes. No production keys or credentials are supplied. Existing historic build_connector_catalog.py and build_incremental_connector_catalog.py and all workflows remain untouched: the historical builder pins version 1.0.0 and the incremental builder pins previous release/count assumptions. They must not be rerun or generalized as a shortcut.

## Fixed review scope

- Current installer main reviewed: 8c8f924fe435203fd3a9ca5e70242ff1499f68ad (existing connector release tag plugin-connectors-v1.0.3, catalog version 1.5.1, 69 entries in each classic/containerd × amd64/arm64 signed catalog). The lock pins every catalog and signature's exact bytes and the unchanged Agent hashes. The public trust key is extracted from the installer source and hash-pinned; there is no override parameter.
- Stock v1.4.10 validator source: a2c8b50b8caea78b704056494ee2a0445151c03b. The stock validator file in the current main is byte-identical to this source. The preflight imports the unchanged image_metadata and checks its source SHA-256 before proceeding; validates strict UID:GID 65534:65534, /app entrypoint, disabled unsafe image defaults (labels, volumes, OnBuild, arbitrary Cmd), correct architecture, OCI/Docker manifest consistency, all content digests, actual archive size and hash. No Docker or image code execution in this tool. The Agent's stock read-only/cap-drop/no-new-privileges behavior is not changed; the exact candidate was separately verified with the official Agent in synthetic CI.
- P001's reviewed commit is 3f4a5f419ca369aee60238ba561fdfd55ea7d662, public image ghcr.io/thingspanel/thingspanel-connector-http-poll@sha256:19a12d71a2304f053565dca6bb71601098677d6561a16878e0b1705693279c7b. The exact same commit must be checked out and both committed source template and on-disk template must match the pinned hash. The supplied archives are locally reconstructed exact public OCI blobs, already stock metadata verified; hash-pinned again here. The approved image index, config and manifest digests are reviewed together in the lock. This tool does not fetch or claim a new registry verification.
- Strictly only P001 service identity, read-only scope, expected health, empty args, existing fixed four shared environment values plus stock synchronization interval. The exact operator field HTTP_POLL_ALLOWED_CIDRS is required, nonsecret, has no default or fixed environment value; the pinned regex refuses empty and /0 including mixed entries. No loose configuration or extra runtime/mounts. Lexical form validation is not IP semantics; the connector's separately tested runtime parser remains authoritative for invalid ranges and network restrictions.

## Run without touching the installer or signed catalogs

From the isolated checkout, provide the already verified exact candidate source and two archives named http-poll-image-linux-amd64.tar and http-poll-image-linux-arm64.tar in the supplied directory (not an existing installed catalog's archive location).

    python3 tools/preflight_p001_unsigned.py --source /path/to/exact-p001-checkout \
      --images /path/to/reviewed-p001-archives > /tmp/p001-unsigned-review.json

The tool invokes stock signature verification against all four pinned current signed baselines; it validates the append solely in memory, proves all 69 old entries and their order plus all envelope fields and Agent hash remain unchanged, checks originals' hashes again, and reports four structural addition previews with 69→70 proposed counts. Classic uses exact config digest, containerd exact OCI manifest digest. The report intentionally has no installable catalog schema, full plugins array, publication/expiry envelope, output catalog filename or signature. There is no --out, --key, signing, upload, release or production path. No network requests are made. Any changed catalog/source/archive/official public trust or expired catalog is a hard blocker requiring new review.

Tests (baseline tests need the committed signed baseline and stock public verifier, not any private key):

    python3 -m unittest discover -s tools -p 'test_p001_unsigned_preflight.py' -v

To exercise the actual candidate source and real archives including tampering and architecture mismatch refusal:

    TP001_PREFLIGHT_SOURCE=/path/to/exact-p001-checkout \
    TP001_PREFLIGHT_IMAGES=/path/to/reviewed-p001-archives \
      python3 -m unittest discover -s tools -p 'test_p001_unsigned_preflight.py' -v

Local verification on the named installer main: all five tests passed *including the real exact archives and exact source*. Existing test_connector_catalog (2) and test_http_expiry_catalog (4) also passed. Four previews independently match the previously inspected unsigned P001 candidate addition, signed baseline hashes unchanged. No real device, production install or public signing action.

## Maintainer handoff (not implemented or authorized by this preflight)

Before any formal connector release, a separately reviewed incremental workflow must pin the approved new release tag/version, precisely reviewed source, exact package/OCI/archive hashes and untouched signed 69-entry baseline and Agent trust; verify the complete existing release asset set and byte preservation, then obtain appropriate maintainer approval and perform authorized signature/release/integration checks separately. Prior baseline asset bytes are not all downloaded by this preflight; their signed metadata and entries are preserved, not independently revalidated as physical files. No other candidate is implicitly approved by this narrowly scoped P001-specific review. No historical workflow or trust root changes. Resource-center approval alone is not an installer catalog release or proof of formal installation.
