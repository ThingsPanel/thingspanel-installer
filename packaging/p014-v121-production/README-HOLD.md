# V121 P014 exact signer review: verified package gates

Exact local branch base e355ee1939bd3a2baf25a87d3e238384e3ff32f4. This commit only adds the new v121 signer path, does not touch old v120 evidence/workflow/catalogs. Package CI52907672169 actual success; exact immutable source/tree/index and 2 archive pins in package/lock. Actual four isolated package gates passed; summary SHA 0ced3f1c361cddc62e12b4b6679d3484ebc838435087c18d6d187187800c8b1f. Draft 504965385 currently contains precisely two reviewed original archives. Independent review and exact lock are recorded separately. This is not a published release, activated catalog or Resource Center approval; only the exact normal main workflow dispatch after ordinary review and exact target readback is authorized.

## Root finalization once four actual package lanes have passed

1. Independently download/verify actual package-level CI terminal records, ZIP/artifact metadata/digests and actual receipt texts for lanes raw original stock, D025, D035 and retained Tempo/D012/D014. Do not use source-only runs or test-image rebuilds as evidence. Source merge must show exact candidate ancestor. Recheck RC version, proposed tag/release all statuses and current signed baseline. Copy exactly those real receipt files into this directory:
   - raw-stock-acceptance.txt
   - d025-stock-acceptance.txt
   - d035-stock-acceptance.txt
   - retained-stock-acceptance.txt
2. Create final-stock-summary.json with schema `tp819-p014-v121-exact-package-stock-gates-v1`, actual `approved_candidate_inputs` dictionary: `candidate_index` exact index SHA with sha256:, `candidate_amd64_child`, `candidate_amd64_config` with sha256:, `candidate_amd64_app_sha256` bare SHA, `candidate_version` 1.0.4, `source_commit`, `source_tree`. Set `all_four_lanes_verified_official_artifact_digest` true only after actual proof. `lanes` is a list of four objects with `lane` names above (raw/d025/d035/retained), actual `run_id`, `attempt`, `head_sha`, `job_id`, `artifact_id`, `artifact_zip_sha256` bare verified ZIP SHA, `acceptance_sha256` bare file SHA, `status` actual success. Pin the real final summary SHA in `plan_p014_v121.py::FINAL_STOCK_SUMMARY_SHA`. Inspect actual marker checks there; any legitimate exact receipt schema variation needs independent review and precise gate adjustment, never remove a functional gate.
3. Root creates exact one authenticated draft with proposed tag plugin-connectors-v1.0.21, unpublished/not latest, and just two verified actual original archives. Verify draft ID + exact two asset IDs/SHA/size. Fill `packaging/p014-v121-lock.json` (do not change any frozen prior or candidate fields):
   - `evidence` retains all 4 actual package evidence hashes and adds exact final-stock-summary.json and four receipt SHA256.
   - `final_stock`: object with `summary_sha256` exact final summary SHA.
   - `draft`: object with exact numeric `id` and `candidate_assets` keyed by two exact tar filenames, each with `asset_id`, `sha256`, `size`.
   - `status`: FINAL_INDEPENDENT_REVIEW only after all gates. No draft/tag reservation here.
4. Fill `packaging/p014-v121-root-review.json` after verifying the exact final lock and above actual evidence. Set status FINAL_INDEPENDENT_REVIEW, authorization p014-v121-only-draft-signing, lock_sha256 actual final lock bytes, draft_id exact reviewed numeric ID, final_stock_result success, final_stock_summary_sha256 actual summary sha. Remaining already known fields must remain exact. Never treat this HOLD file as approval. No secrets.
5. Run local full gate tests using exact original raw archives:
   `TP819_V121_ARCHIVES=<actual local original-archives-reviewed> PYTHONDONTWRITEBYTECODE=1 python3 tools/test_p014_v121_review.py`.
   The tests confirm exact 99 retained entries, 200 retained binary assets, original archive content, exact baseline trust, final review and mismatch rejection. When HOLD, lock deliberately rejects; signer workflow must not be dispatched.
6. Normal isolated reviewed PR/merge, recheck actual installer main and exact draft target commit (ordinary prior workflow requires draft target_commitish = actual reviewed main revision). When and only when root final validation passes, use normal manual signer workflow on reviewed main with exact tag, draft ID, main SHA and independent final root review bytes SHA. It retains prior pinned actions, isolated signer secret access only in the existing official Actions signer step after the full verified gates, and does not publish or activate. Separate public readback and later default activation required.

The workflow skeleton is not a resource center or default activation request. Raw stock and synthetic supplier mock tests do not prove actual real provider or physical hardware.
