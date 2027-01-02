# Isolated connector pair review

This manual workflow prepares signed catalog candidates for one existing unpublished prerelease draft. It cannot publish, create a release, overwrite assets, change Pages inputs or switch the installed catalog. The old catalog, release, trust root, installer and agent remain unchanged.

The review lock pins the previous 210 asset records and the exact four new catalog digests. The four new archive IDs are fixed in the staging tool. Only the two reviewed additions are allowed. Their per-architecture config IDs are used for classic Docker. Containerd uses the manifest digest referencing the same config in the same archive. Both are checked from archive bytes, along with every blob, the single repository tag and the exact source/revision labels. The generic catalog builder remains unchanged.

Run `python3 -B tools/test_connector_pair.py` for regression tests and `python3 -B tools/review_connector_pair.py --out OUT --stock STOCK` to verify the four release-named archive files and regenerate unsigned candidates. Omitting stock checks the catalog plan only.

For this one draft only, after review and merge, verify that main contains exactly the reviewed changes and retarget the draft to that commit. Dispatch only against that exact main revision with the draft number and review lock SHA-256. The signing job has no write permissions and only signs the four pinned byte strings. Stage verifies all signatures before appending and reads back every digest. On any partial upload, stop and inspect the draft. Do not retry blindly.

This draft intentionally lacks the 200 retained image archives and two agents. Their original GitHub metadata is checked, but their bytes are not copied or accepted for publication. Do not publish or activate this draft. A separate review must cover all retained inputs, platform installation, data readback, the ThingPark webhook route, rollback and release authorization.
