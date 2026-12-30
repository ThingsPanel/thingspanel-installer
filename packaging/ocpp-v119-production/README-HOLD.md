# OCPP 2.0.0 independent engineering staging — exact inputs reviewed

This source tree adds an OCPP-specific local equivalent of the reviewed SunSpec v118 draft-only signer. It is based on installer main 710a0a154c8e343cc3391b2717de35194bde909c; the prior v118 code, stock signer, default installer, Pages and other workflows remain unchanged.

V119 uses the *still-live signed v117 baseline*, not staged v118. The four catalogs preserve the other 99 entries (including SunSpec 1.0.0) and all 200 retained binary/Agent assets. This is a sibling engineering stage, never a combined successor/default or market listing. Do not execute if live baseline advances.

Source-stock receipt is the earlier actual original runtime source 62e3bb65462d29c5c035fc23e3ed4f007dcae930, run 52676000840. Do not call that final-source-build stock acceptance. Final native package source 5df27f36ff1925394ab67f7bd8db2d1144604028 (74 original license files including 24 OCA schemas and actual builder notices) has independent exact AMD64 archive OCPP1.6J stock receipt run 52679587282; native archive pair verified, no rebuild. Neither evidence implies real hardware or 2.x stock lifecycle.

The reviewed lock and receipt pin actual private draft 503440027 and exact assets 969482803 (AMD64) and 969502346 (ARM64) with uploaded state, size and SHA, verified via actual readback. Source PR2 merged as bda77fb6fcfc8c538dff63db85df031999f667b5 following original native package stock receipt. Only the reviewed merged workflow may stage signatures; this is not a public or default activation. Workflow restricts exact repository/main/tag, verifies old live signatures, exact archive identities and scope before isolated signer; prior generic official verifier and trust root are reused unmodified. All actual asset writes must target existing private draft, never publish or modify default.

Offline tests only:
OCPP_LOCAL_ARCHIVES=/path/to/exact/tars PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tools -p 'test_ocpp_v119.py' -v
The real raw tar archives are not committed. No secrets or private signing materials included.
