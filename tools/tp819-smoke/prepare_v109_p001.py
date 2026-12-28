"""Reuse exact packaged-stock T039/T053 fixtures with unmodified default Pages installer."""
import hashlib,pathlib,subprocess,sys

SOURCE='8f596ccdf6421b1e1f2177a3c2556c50c3ac9707'
PACKAGE_SOURCE='00de0512b7ab19ca86ff6e1aec228653853c86d9'
IMAGE='sha256:2b75c4aa415e31dfc14585462644666034d27091ab042887e60f13d542bf55c7'
PINS={
'run.sh':'3258ef9a97f548e59682747c9d0269f95b1d829c0a375ea6f2cc0ff84fe180e0',
'prepare_stack.py':'0e762266d047c3550d9caf09333cd64fa7ff964d2f84d52f82344c9e3b3c9529',
'lab_api.py':'de8cb4a693c536913d92a332a7acbc079bab0c71268f26bce13160f58f609099',
'install_evidence.py':'a32aec6f91becf16f3f43a90cd1bf6c7c684f722684936649fd05e470972889f',
'activation_evidence.py':'104fb05e9c1fa121a4f8d672b05bb3655f830faab1d04d0d5f31ef31ac76365c',
'packaged_v111/install.py':'2affd8e699361ac2bebae1563523224118cd52c2513210ac77796314e4acb38a',
'packaged_v111/verify_policy.py':'321946a1de3d37eadc10bf69daf6e8ebe7723a1f8270cee61608f563372c4361',
'source_guards/bind.py':'8e331ce2affc83b698c3ef0badac079b5f5c54297700d9f371a4543721fbf6a2',
'source_guards/readback.py':'ae52378bd13fe7b493d9312bfb1a84872c69cf55e559a59017146952556bf71a',
'source_guards/simulator.go':'64e596af03945bc6b8ac67bf5646a3a8a6f0bfe1176bfc6201ec72d050aa5c0f',
'source_guards/T039-amsleser.json':'fe36f91aa3272b41d04a486a59cfe0567a736d5a3a78cc96a3170c80f9da9fa0',
'source_guards/T039-baseline.json':'ec8dd000a3a531184382da94b3af72862011d5018701b90a9812f177b32b327a',
'T053-cozify.json':'6b7826760ac2a4287b80c0320ca7e2fb752a4eb137f458fc0b39b5a3a9514fa8',
'p001_bind.py':'33f46f570b96037054b1977814a5030c049faf0a5786cab026ca386e56114fa0',
'readback.py':'b4827fc174b4caa3a4433a7d3aef1f89572ed9cb53b9bba49a95f346bdb91334',
'simulator.go':'d30a63635c453cfeaab4eaee36faae30e2d022ac417689e9520a4249d795a740',
'T001-apsystems-ez1.json':'d60ca19c247d2d50008cf568f070a1349ccda320dde6ab5c4bf1e6b9f837b173',
'T007-iammeter-1p.json':'1e45f158eb60ce36b8e722389466bb7aa0525a41bc707fe81ed50a9f7b0742f2',
'fixtures/getOutputData':'8fc533ddb9fb093fb02d52e17b792401eba1c76cb79d074e3d5f0d5191537f7b',
'fixtures/api/monitorjson':'c6e1a4c599154c1207a82e15058fe43c9b55ff9b15e834fb90d59337db3715b6'}

def replace_once(s,old,new):
    assert s.count(old)==1,old
    return s.replace(old,new)

def generate(source,out):
    assert subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()==SOURCE
    assert not subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip()
    ci=source/'ci/v1410'
    for f,h in PINS.items():assert hashlib.sha256((ci/f).read_bytes()).hexdigest()==h,f
    install=(ci/'packaged_v111/install.py').read_text()
    install=replace_once(install,'from lab_api import *','''from lab_api import *
import subprocess
def clean_target():
    subprocess.run(['python3',os.environ['TP819_OFFICIAL_SMOKE_HELPER'],'clean'],check=True)
''')
    install=replace_once(install,"entries=[c for c in catalog if c.get('id')=='http-poll']",'''assert isinstance(catalog,list) and len(catalog)==len({c['id'] for c in catalog})
byid={c['id']:c for c in catalog}
assert byid['http-adapter']['version']=='1.2.1' and byid['http-poll']['version']=='1.1.1'
print('PASS stock catalog API preserves HTTP adapter and exact HTTP poll',flush=True)
entries=[c for c in catalog if c.get('id')=='http-poll']''')
    install=replace_once(install,"assert not entry.get('installation'),'fresh isolated run required'","""assert not entry.get('installation'),'fresh isolated run required'
clean_target()
print('PASS official on-demand image absent before install',flush=True)""")
    install=replace_once(install,"print('PASS missing CIDR stays pending_config without starting plugin')","""clean_target()
print('PASS official on-demand image absent with missing CIDR',flush=True)
print('PASS missing CIDR stays pending_config without starting plugin')""")
    install=replace_once(install,"    assert api('GET','/api/v1/plugin/installs/'+row['id'],admin).get('state')=='pending_config'","""    assert api('GET','/api/v1/plugin/installs/'+row['id'],admin).get('state')=='pending_config'
    clean_target()""")
    install=replace_once(install,"print('PASS invalid CIDR and IPv4/IPv6 /0 rejected by platform form')","""clean_target()
print('PASS official on-demand image absent after forbidden CIDRs',flush=True)
print('PASS invalid CIDR and IPv4/IPv6 /0 rejected by platform form')""")
    new_install=ci/'packaged_v111/install_official.py'
    assert not new_install.exists()
    new_install.write_text(install)
    raw=(ci/'run.sh').read_text()
    # Keep exact original Linux disposable-runner constraints, teardown,
    # pinned official stack bootstrap, fixture build and readback. Remove all
    # candidate-backend, lab-trust, registry, image-build and command paths.
    s=raw[:raw.index('GUARDS=')]
    s+=raw[raw.index('BASE=$(dirname'):raw.index('note "P001 real platform acceptance')]
    s+=f'''note 'P001 official signed v109 DEFAULT Pages stock synthetic acceptance; control not exercised'
note 'fixture source {SOURCE}; package source {PACKAGE_SOURCE}'
'''
    s+=raw[raw.index('note "installer v1.4.10 commit'):raw.index('if [[ "${TP819_COMMAND_CONTROL_GATE:-0}" == 1 ]]; then\n  STAGE=candidate-backend-image')]
    s+='step native-bootstrap python3 config/native/prepare.py --bootstrap\n'
    chunk=raw[raw.index('step start-official-stack'):raw.index('# Validate the exact official AMD64 Agent binary')]
    chunk=replace_once(chunk,'TP819_COMMAND_CONTROL_GATE="${TP819_COMMAND_CONTROL_GATE:-0}" python3','python3')
    chunk=replace_once(chunk,"('v1.4.9-owner' if os.environ['TP819_COMMAND_CONTROL_GATE']=='1' else 'v1.4.9')","'v1.4.9'")
    s+=chunk
    s+=f'''IMAGE='{IMAGE}'
step exact-clean-image-absent python3 "$TP819_OFFICIAL_SMOKE_HELPER" clean
SIM="$CI/simulator.go"
FIXTURE="$CI/fixtures"
'''
    simblock=raw[raw.index('step build-simulator env'):raw.index('step start-official-agent ')]
    s+=simblock
    s+='''step start-official-agent python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate
grep -Fx 'PASS stock updater default Pages verified exact v109 signed catalog/signature/Agent; 95 entries, 94 retained, on-demand image absent' "$BASE/private/start-official-agent.log" >> "$E"
STAGE=actual-install
set +e
PYTHONPATH="$CI" python3 "$CI/packaged_v111/install_official.py" > "$BASE/private/install.log" 2>&1
install_rc=$?
set -e
python3 "$CI/install_evidence.py" "$BASE/private/install.log" >> "$E"
grep -E '^PASS (catalog exposes required CIDR operator field without default|missing CIDR stays pending_config without starting plugin|invalid CIDR and IPv4/IPv6 /0 rejected by platform form|explicit isolated fixture CIDR accepted via official config API|stock catalog API preserves HTTP adapter and exact HTTP poll|official on-demand image absent (before install|with missing CIDR|after forbidden CIDRs))$' "$BASE/private/install.log" >> "$E" || true
python3 "$CI/activation_evidence.py" >> "$E"
if ((install_rc)); then exit "$install_rc"; fi
note 'PASS official API install state enabled; not merely a health probe'
step exact-v111-runtime-policy python3 "$CI/packaged_v111/verify_policy.py" "$IMAGE" 0
step exact-production-running-policy python3 "$TP819_OFFICIAL_SMOKE_HELPER" running
grep -Fx 'PASS exact on-demand signed v1.1.1 image and production environment, UID/GID, read-only rootfs, caps, no privilege, explicit fixture CIDR, 10s, health and default managed control disabled' "$BASE/private/exact-production-running-policy.log" >> "$E"
step exact-release-archive-byte-check python3 "$TP819_OFFICIAL_SMOKE_HELPER" archive
grep -Fx 'PASS exact public archive SHA256 cccbed293ee18951c57c5be27bce5747aae4c9813eb045020eb1b06949d93e6f size 6758400' "$BASE/private/exact-release-archive-byte-check.log" >> "$E"
'''
    # Reuse exact T001/T007 baseline first, then the exact T039/T053 fixture.
    # Both baseline devices must unbind before the private simulator is replaced.
    s+='''
step baseline-tenant-discovery-bind python3 "$CI/p001_bind.py"
step baseline-broker-scope python3 tools/scope_sync.py once --stack-dir "$PWD"
STAGE=baseline-readback-unbind
note "START $STAGE"
rc=0
python3 "$CI/readback.py" > "$BASE/private/baseline-readback.log" 2>&1 || rc=$?
grep -E '^(PASS|FAIL_GATE) (T001|T007) (bound device discovery|exact current values through tenant API|exact history data through tenant API|online through tenant API|unbound device discovery)$' "$BASE/private/baseline-readback.log" >> "$E" || true
if ((rc)); then exit "$rc"; fi
note "PASS $STAGE"
mv "$TP819_LAB_DIR/p001-bound-ids.json" "$BASE/private/baseline-bound-ids.json"
step stop-baseline-simulator docker rm -f "$TP819_PROJECT-simulator"
SIM="$CI/source_guards/simulator.go"
FIXTURE="$BASE/private/fixture"
mkdir -m 755 "$FIXTURE"
printf 'baseline\\n' > "$FIXTURE/phase"
cp "$CI/source_guards/T039-baseline.json" "$FIXTURE/T039"
chmod 444 "$FIXTURE/phase" "$FIXTURE/T039"
'''
    s+=simblock
    bind=raw[raw.index('  STAGE=actual-tenant-discovery-bind'):raw.index('else\n  step actual-tenant-discovery-bind')]
    s+=bind
    s+='''step refresh-broker-scope python3 tools/scope_sync.py once --stack-dir "$PWD"
STAGE=actual-readback-unbind
set +e
PYTHONPATH="$CI" python3 "$CI/source_guards/readback.py" > "$BASE/private/readback.log" 2>&1
readback_rc=$?
set -e
'''
    allow=next(line.strip() for line in raw.splitlines() if line.strip().startswith("grep -E '^(PASS|FAIL_GATE) (T039|T053)"))
    s+=allow+'\n'
    s+='''if ((readback_rc)); then exit "$readback_rc"; fi
note 'PASS actual-readback-unbind'
note 'PASS OFFICIAL SIGNED P001 1.1.1 DEFAULT PAGES on-demand install, T001/T007 baseline and T039/T053 synthetic current/history/invalid rejection/recovery/online/unbind; managed control disabled; no real device or portable template publication'
'''
    for forbidden in ('lab-only-key','lab-signing-key','lab-sign-catalog','--trust-root','docker pull','docker tag','build-local-image','docker build','TP819_CANDIDATE_BACKEND','TP819_COMMAND_CONTROL_GATE','TP819_PUBLIC_DIGEST_SMOKE','control_dispatch.py','airgradient_dispatch.py'):
        assert forbidden not in s,forbidden
    assert s.count('"$CI/source_guards/bind.py"')==1 and s.count('"$CI/source_guards/readback.py"')==1
    out.write_text(s)

if __name__=='__main__':
    source,out=map(pathlib.Path,sys.argv[1:]);generate(source,out)
