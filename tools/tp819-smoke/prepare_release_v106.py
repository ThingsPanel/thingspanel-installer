"""Reuse exact verified platform setup prefix; stop before any test image or vendor fixture."""
import hashlib,pathlib,subprocess,sys
source,out=map(pathlib.Path,sys.argv[1:])
assert subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()=='90d5509507b29f74597007b31f98837754e0c1aa'
raw=(source/'ci/v1410/run.sh').read_bytes()
assert hashlib.sha256(raw).hexdigest()=='18d1079c368966f565f1707b6154ea49b37d0eaff54a4057ae1f076e59073b90'
for name,h in [('prepare_stack.py','0e762266d047c3550d9caf09333cd64fa7ff964d2f84d52f82344c9e3b3c9529'),('lab_api.py','de8cb4a693c536913d92a332a7acbc079bab0c71268f26bce13160f58f609099')]:
    assert hashlib.sha256((source/'ci/v1410'/name).read_bytes()).hexdigest()==h
s=raw.decode().split('# Validate the exact official AMD64 Agent binary')[0]
s=s.replace('P017 synthetic monitoring and control candidate platform acceptance: Linux x86_64 GitHub-hosted Docker Engine, no registry/market publication, synthetic fixtures only','${TP819_TASK} official signed public v106 release installation smoke: Linux x86_64 disposable runner, no device/network fixture or control')
s+='''
step exact-release-clean python3 "$TP819_OFFICIAL_SMOKE_HELPER" clean
step exact-release-activate python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate "$BASE/private"
grep -Fx 'PASS official stock root verified exact v106 public catalog/signature/Agent hashes; image absent' "$BASE/private/exact-release-activate.log" >> "$E"
STAGE=exact-release-install
set +e
python3 "$TP819_OFFICIAL_SMOKE_HELPER" install "$CI" > "$BASE/private/exact-release-install.log" 2>&1
rc=$?
set -e
grep -E '^(PASS (stock catalog|missing CIDR|forbidden CIDRs|exact installed image)|SAFE INSTALL )[a-zA-Z0-9 :;.,_{}"-]+$' "$BASE/private/exact-release-install.log" >> "$E" || true
if ((rc)); then exit "$rc"; fi
step exact-release-archive python3 "$TP819_OFFICIAL_SMOKE_HELPER" archive
grep -E '^PASS exact public archive SHA256 [a-f0-9]{64} size [0-9]+$' "$BASE/private/exact-release-archive.log" >> "$E"
note "PASS OFFICIAL SIGNED ${TP819_TASK} v1.0.2 RELEASE INSTALL; no Pages, vendor monitoring/control, upgrade or real hardware acceptance claimed"
'''
assert all(v not in s for v in ('lab-only-key','lab-signing-key','docker pull','docker tag','docker build','start-simulator','fixture-ca'))
out.write_text(s)
