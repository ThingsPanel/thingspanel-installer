"""Generate a disposable raw-signed stock P019 monitoring harness from exact successful source.
No test CA inside plugin, no registry pull, no local signature/trust overrides, no real commands.
"""
import hashlib,pathlib,subprocess,sys
SOURCE='a1ab86ebeb09bb52fa2e065ebaf937877c458489'
PINS={'ci/v1410/run.sh':'78b3364ff1bedeedcbe00ce4b4ff77a81ffc80f10336ee21932c8b6d70298697','ci/v1410/lab_install_p019.py':'828a9e2957ddf05c5851de69c99ef17f60ee3b5507a60efe8a290f90c2d61da0','ci/v1410/p019_bind.py':'2f63e54f62561c934d7af0bf0632c419d0334d3e2f7912abfb76fa79ceeb2da7','ci/v1410/readback.py':'0726a245561075bac3e6fe45ef6030f1fd207c4e1d74fad72a26a046ae1b38bf','cmd/labsim/main.go':'102e6c63df8892b70c86189b5cbdd4878d094a4adad62aeff9c4bc1fadbbb15f','ci/v1410/prepare_stack.py':'0e762266d047c3550d9caf09333cd64fa7ff964d2f84d52f82344c9e3b3c9529','ci/v1410/lab_api.py':'de8cb4a693c536913d92a332a7acbc079bab0c71268f26bce13160f58f609099'}
def replace_once(s,a,b):
 assert s.count(a)==1,a
 return s.replace(a,b)
def generate(source,out):
 assert subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()==SOURCE
 assert not subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip()
 for path,sha in PINS.items():assert hashlib.sha256((source/path).read_bytes()).hexdigest()==sha,path
 ci=source/'ci/v1410'
 install=(ci/'lab_install_p019.py').read_text()
 install=replace_once(install,'from lab_api import *','''from lab_api import *
import subprocess
def clean_target():
    subprocess.run(['python3',os.environ['TP819_OFFICIAL_SMOKE_HELPER'],'clean'],check=True)
''')
 install=replace_once(install,"previous=entry.get('installation')","""assert entry.get('version')=='1.0.2' and not entry.get('installation'),'fresh exact 1.0.2 install required'
field=entry.get('fields',{}).get('HOMEMATIC_ALLOWED_CIDRS')
assert isinstance(field,dict) and field.get('required') is True and field.get('secret') is False and not field.get('default') and field.get('pattern')
print('PASS catalog exposes required CIDR operator field without default',flush=True)
assert len(catalog)==len({e['id'] for e in catalog})
byid={e['id']:e for e in catalog}
assert byid['http-adapter']['version']=='1.2.1' and byid['http-poll']['version']=='1.1.1' and byid['shelly-local']['version']=='1.0.4'
print('PASS stock catalog API preserves HTTP adapter and HTTP poll',flush=True)
clean_target()
print('PASS official on-demand image absent before install',flush=True)
previous=entry.get('installation')""")
 a=install.index('if previous:');b=install.index("assert row.get('id')",a)
 install=install[:a]+'''assert not previous
row=api('POST','/api/v1/plugin/installs',admin,{'plugin_id':'homematic-local','config':{}},headers={'Idempotency-Key':'tp819-lab-p019-default-missing'})
assert row.get('state')=='pending_config' and row.get('id') and row.get('generation',0)==0
assert not row.get('config',{}).get('HOMEMATIC_ALLOWED_CIDRS')
clean_target()
print('PASS official on-demand image absent with missing CIDR',flush=True)
print('PASS missing CIDR stays pending_config without starting plugin',flush=True)
# Continue same install only with explicit exact synthetic CIDR.
'''+install[b:]
 # Exact official API route validated prior successful P045 flow in source.
 install=replace_once(install,"assert row.get('id')","""assert row.get('id')
for bad in ('0.0.0.0/0','::/0','0.0.0.0/00','not-cidr','172.31.219.240/32,0.0.0.0/0'):
    try:
        api('PUT','/api/v1/plugin/installs/'+row['id']+'/config',admin,{'config':{'HOMEMATIC_ALLOWED_CIDRS':bad}})
    except RuntimeError as exc:
        assert 'HTTP 400' in str(exc) or 'returned code 400' in str(exc)
    else: raise AssertionError('invalid CIDR accepted')
    assert api('GET','/api/v1/plugin/installs/'+row['id'],admin).get('state')=='pending_config'
    clean_target()
print('PASS invalid CIDR and IPv4/IPv6 /0 rejected by platform form',flush=True)
print('PASS official on-demand image absent after forbidden CIDRs',flush=True)
row=api('PUT','/api/v1/plugin/installs/'+row['id']+'/config',admin,{'config':{'HOMEMATIC_ALLOWED_CIDRS':'172.31.219.240/32'}})
assert row.get('state') in ('installing','enabled') and row.get('config',{}).get('HOMEMATIC_ALLOWED_CIDRS')=='172.31.219.240/32'
print('PASS explicit isolated fixture CIDR accepted via official config API',flush=True)""")
 install=replace_once(install,"if row.get('state')=='enabled':","if row.get('state')=='enabled':\n        assert row.get('version')=='1.0.2' and row.get('health')=='ok'")
 (ci/'lab_install_official_p019.py').write_text(install)
 # Exclude the sole HTTPS control fixture; no CA creation or trust overrides.
 # All GRID/PLUG original tuples and polling values are preserved.
 bind=(ci/'p019_bind.py').read_text()
 bind=replace_once(bind,",\n    ('CONTROL','plug',42010,6,{'power_w':0,'energy_kwh':3.5,'current_a':0,'relay_on':False},None)","")
 bind=replace_once(bind,"serial='00000000000001' if task=='CONTROL' else 'TESTCCU123'","serial='TESTCCU123'")
 bind=replace_once(bind,"    if task=='CONTROL': cfg.update({'scheme':'https','statechannel':2,'timeout_seconds':10})\n","")
 bind=replace_once(bind,"'synthetic Homematic monitoring/control fixture' if task=='CONTROL' else 'synthetic read-only Homematic test'","'synthetic read-only Homematic test'")
 a=bind.index("    if task=='CONTROL':\n");b=bind.index("    cid=api(",a)
 bind=bind[:a]+bind[b:]
 bind=replace_once(bind,"    if task=='CONTROL': pc['control_enabled']=True\n","")
 assert 'CONTROL' not in bind and '/device/model/commands' not in bind
 bind=replace_once(bind,"assert len({v['device_id'] for v in state.values()})==3","assert set(state)=={'GRID','PLUG'} and len({v['device_id'] for v in state.values()})==2")
 bind=replace_once(bind,"assert json.loads(detail['protocol_config'])==pc","assert json.loads(detail['protocol_config'])==pc and pc.get('control_enabled') is not True")
 (ci/'p019_bind_official.py').write_text(bind)
 read=(ci/'readback.py').read_text()
 read=replace_once(read,"assert set(state)=={'GRID','PLUG','CONTROL'}\nstate.pop('CONTROL')","assert set(state)=={'GRID','PLUG'}")
 (ci/'readback_official.py').write_text(read)
 # A standalone fixture only reuses original monitor handler. Exclude control.go completely:
 # no TLS listener, no setValue handler, no command can affect a simulated state.
 sim=source/'cmd/labsim/main.go'
 monitor=replace_once(sim.read_text(),'\tgo runControlFixture()\n','')
 (source/'raw-signed-monitor-simulator.go').write_text(monitor)
 s=(ci/'run.sh').read_text()
 s=replace_once(s,'P019 real platform acceptance: Linux x86_64 GitHub-hosted Docker Engine, no registry/market publication, synthetic fixtures only','P019 official signed v110 DEFAULT Pages raw exact production monitoring: Linux x86_64 disposable runner only; no control/TLS overlay')
 a=s.index('# Validate the exact official AMD64 Agent binary');b=s.index('step start-official-agent ',a)
 s=s[:a]+'''# Only default Pages + original stock trust; image absent before activation/installation.
step exact-clean-image-absent python3 "$TP819_OFFICIAL_SMOKE_HELPER" clean
# Exact accepted fixture monitor code only; no control listener/certificate.
step build-simulator env CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -o "$BASE/private/simulator" "$REPO/raw-signed-monitor-simulator.go"
chmod 755 "$BASE/private/simulator"
mkdir -m755 "$BASE/private/fixture-state"
printf '%s\\n' '{"phase":"baseline"}' > "$BASE/private/fixture-state/state.json"
chmod 644 "$BASE/private/fixture-state/state.json"
step start-simulator docker run -d --name "$TP819_PROJECT-simulator" --network "${TP819_PROJECT}_thingspanel_network" --ip 172.31.219.240 --user 65534:65534 --read-only --cap-drop ALL --security-opt no-new-privileges --mount "type=bind,source=$BASE/private/simulator,target=/app,readonly" --mount "type=bind,source=$BASE/private/fixture-state,target=/fixture,readonly" --env P019_LAB_STATE=/fixture/state.json --entrypoint /app alpine@sha256:bc21487101ae47172509130ee1092cc273a831968d64b617776d1f69c81e42ab
'''+s[b:]
 a=s.index('step start-official-agent ');b=s.index('\nSTAGE=actual-install',a)
 s=s[:a]+'''step start-official-agent python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate
grep -Fx 'PASS stock updater default Pages verified exact v110 signed catalog/signature/Agent; 95 entries, P045 1.0.4 peer and 93 unchanged entries, on-demand image absent' "$BASE/private/start-official-agent.log" >> "$E"
'''+s[b:]
 s=replace_once(s,'"$CI/lab_install_p019.py"','"$CI/lab_install_official_p019.py"')
 needle='python3 "$CI/install_evidence.py" "$BASE/private/install.log" >> "$E"'
 s=replace_once(s,needle,needle+'''
grep -E '^PASS (stock catalog API preserves HTTP adapter and HTTP poll|catalog exposes required CIDR operator field without default|explicit isolated fixture CIDR accepted via official config API|official on-demand image absent (before install|with missing CIDR|after forbidden CIDRs)|missing CIDR stays pending_config without starting plugin|invalid CIDR and IPv4/IPv6 /0 rejected by platform form)$' "$BASE/private/install.log" >> "$E" || true''')
 a=s.index('# Previous isolated observer');b=s.index('STAGE=actual-readback-unbind',a)
 s=s[:a]+'''step exact-production-running-policy python3 "$TP819_OFFICIAL_SMOKE_HELPER" running
grep -Fx 'PASS production image exact app bytes; no fixture CA mounts or trust override' "$BASE/private/exact-production-running-policy.log" >> "$E"
grep -Fx 'PASS exact on-demand signed v1.0.2 image and production environment, UID/GID, read-only rootfs, caps, no privilege, explicit fixture CIDR, 10s and health' "$BASE/private/exact-production-running-policy.log" >> "$E"
step exact-release-archive-byte-check python3 "$TP819_OFFICIAL_SMOKE_HELPER" archive
grep -Fx 'PASS exact public archive SHA256 07ca9f3ba06351c09dd2c7b9c6496a19cc98bd0bbc1a73734659faa66702cda5 size 6768640' "$BASE/private/exact-release-archive-byte-check.log" >> "$E"
step actual-tenant-discovery-bind python3 "$CI/p019_bind_official.py"
step refresh-broker-scope python3 tools/scope_sync.py once --stack-dir "$PWD"
'''+s[b:]
 s=replace_once(s,'"$CI/readback.py"','"$CI/readback_official.py"')
 s=replace_once(s,"note 'PASS PLATFORM ACCEPTANCE (synthetic monitoring and control; test CA layer); physical hardware and formal release NOT tested'","note 'PASS P019 OFFICIAL SIGNED DEFAULT PAGES raw exact production 1.0.2 on-demand installation and GRID/PLUG synthetic monitoring acceptance; separate CA-only fixture control evidence is NOT a raw signed control test; physical hardware NOT tested'")
 for forbidden in ('lab-only-key','lab-signing-key','lab-sign-catalog','--trust-root','TP819_CANDIDATE_REF','docker pull','docker tag','build-local-image','docker build','control_acceptance.py','runControlFixture','fixture-ca','P019_CONTROL_CERT','SSL_CERT_FILE'):
    assert forbidden not in s,forbidden
 out.write_text(s)
if __name__=='__main__':generate(*map(pathlib.Path,sys.argv[1:]))
