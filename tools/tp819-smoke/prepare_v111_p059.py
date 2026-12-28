"""Generate immutable raw signed stock P059 monitoring-only harness. Local test only."""
import hashlib,pathlib,sys
SOURCE='f55e757df64cf74f8017de36232f84b75f261657'
PINS={
 'run.sh':'d563b4b5ff59ece29da61869bd747bac8f57a65fc39e0f3b655376476c9f0657',
 'lab_install_p059.py':'7a3ad4ac709a2b9717294beb871461ba0fe582097ded103c89b534f1ddd18181',
 'p059_bind.py':'f62d8d075b7485d2134b9135b8d49a1a90292e2bdd23449ad5d25ce4759591df',
 'readback.py':'21ea05da063721fa7a981e2edc7b595885740561296f4b05e435e5419ed46ae8',
 'lab_api.py':'de8cb4a693c536913d92a332a7acbc079bab0c71268f26bce13160f58f609099',
 'prepare_stack.py':'0e762266d047c3550d9caf09333cd64fa7ff964d2f84d52f82344c9e3b3c9529',
 'activation_evidence.py':'4da4673aed9deb1c8a072f73b6acec3ff33d72251cc6536c49996eedf3791537',
 'install_evidence.py':'ab7e86a2a6f9cf26bd8b76f70c7e7bdbd78fca4edb6fd37ed424a549c9a198af'
}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def once(s,a,b):
 assert s.count(a)==1,a
 return s.replace(a,b,1)
def generate(source,out):
 ci=source/'ci/v1410'
 for n,d in PINS.items():assert sha(ci/n)==d,n
 fixture=pathlib.Path(__file__).with_name('raw_p059_monitor.original.go')
 assert sha(fixture)=='029bf02af54bb204254bf9e3eb98cc05af055c182ae91c05294543fb96cc75bb'
 # Exact previously platform-tested 1.0.1 monitoring-only fixture; source
 # values unchanged. Split mux construction for offline tests only.
 sim=fixture.read_text()
 sim=once(sim,'func serve(port, typ, uid string, features []string, events []any) {','func monitorMux(typ, uid string, features []string, events []any) *http.ServeMux {')
 sim=once(sim,'\tlog.Fatal(http.ListenAndServe(":"+port, mux))','\treturn mux\n}\nfunc serve(port, typ, uid string, features []string, events []any) {\n\tlog.Fatal(http.ListenAndServe(":"+port, monitorMux(typ,uid,features,events)))')
 assert 'ListenAndServeTLS' not in sim and '/evse/stop_charging' not in sim and 'MethodPost' not in sim
 (source/'raw-signed-monitor-simulator.go').write_text(sim)
 bind=(ci/'p059_bind.py').read_text()
 bind=once(bind,"{'endpoint':'https://172.31.219.240:8443','interval_seconds':10,'username':'fixture-control','password':'fixture-only-not-real'}","{'endpoint':'http://172.31.219.240:8080','interval_seconds':10}")
 a=bind.index('# Identical command model');b=bind.index('for task,uid,config,expected in tasks:',a);bind=bind[:a]+bind[b:]
 a=bind.index("    if task in ('WARP4','WARP4DENY'):");b=bind.index("    gate(task+'-device-config')",a);bind=bind[:a]+bind[b:]
 bind=once(bind,"json.dumps({**ident, 'enable_stop_control': task=='WARP4'},separators=(',',':'))","json.dumps(ident,separators=(',',':'))")
 bind=once(bind,"external['enable_stop_control'] is (task=='WARP4')","external.get('enable_stop_control') is not True")
 bind=once(bind,"    persist(task,{'device_id':d['id']","    assert api('GET','/api/v1/command/datas/'+d['id'],tenant) in ([],None)\n    persist(task,{'device_id':d['id']")
 bind=once(bind,"assert len({x['device_id'] for x in state.values()})==3","assert set(state)=={'WARP4','WARP2WEM'} and len({x['device_id'] for x in state.values()})==2")
 assert 'https://172.31' not in bind and 'WARP4DENY' not in bind and '/device/model/commands' not in bind and '/command/datas/pub' not in bind
 (ci/'p059_bind_official.py').write_text(bind)
 read=(ci/'readback.py').read_text()
 read=once(read,"assert set(state)=={'WARP4','WARP4DENY','WARP2WEM'}","assert set(state)=={'WARP4','WARP2WEM'}")
 (ci/'readback_official.py').write_text(read)
 install=(ci/'lab_install_p059.py').read_text()
 install=once(install,'from lab_api import *','from lab_api import *\nimport subprocess,re\ndef clean_target():\n    subprocess.run(["python3",os.environ["TP819_OFFICIAL_SMOKE_HELPER"],"clean"],check=True,stdout=subprocess.DEVNULL)')
 install=once(install,"assert not entry.get('installation'),'fresh isolated run required'","assert not entry.get('installation'),'fresh isolated run required'\nclean_target()\nprint('PASS official on-demand image absent before install',flush=True)")
 install=once(install,"print('PASS missing CIDR stays pending_config without starting plugin')","clean_target()\nprint('PASS official on-demand image absent with missing CIDR',flush=True)\nprint('PASS missing CIDR stays pending_config without starting plugin')")
 install=once(install,"    assert api('GET','/api/v1/plugin/installs/'+row['id'],admin).get('state')=='pending_config'","    assert api('GET','/api/v1/plugin/installs/'+row['id'],admin).get('state')=='pending_config'\n    clean_target()")
 install=once(install,"assert 'HTTP 400' in str(exc) or 'returned code 400' in str(exc)", "assert re.fullmatch(r'PUT /api/v1/plugin/installs/[A-Za-z0-9-]+/config: (?:HTTP 400(?:, code [A-Za-z0-9]+)?|returned code 400)',str(exc))")
 install=once(install,"print('PASS invalid CIDR and IPv4/IPv6 /0 rejected by platform form')","print('PASS invalid CIDR and IPv4/IPv6 /0 rejected by platform form')\nprint('PASS official on-demand image absent after forbidden CIDRs',flush=True)")
 install=once(install,"assert row.get('version')=='1.0.2'","assert row.get('version')=='1.0.2' and row.get('health')=='ok'")
 (ci/'lab_install_official_p059.py').write_text(install)
 s=(ci/'run.sh').read_text()
 s=once(s,'REPO=$(pwd -P)','python3 "$TP819_OFFICIAL_SMOKE_HELPER" check-pins\nREPO=$(pwd -P)')
 s=once(s,'P059 immutable packaged candidate stock acceptance: Linux x86_64 GitHub-hosted Docker Engine, no registry/market publication, synthetic fixtures only','P059 official signed DEFAULT Pages raw monitoring-only acceptance: Linux x86_64 disposable runner')
 s=once(s,'note "exact packaged source 18c2d192e26cdb070e47ba1cd362d2953326ecac; candidate CI52351640059 receipt ca702504207fbf70ccd2e3409d758657647bc2710087adbe47722e2bb0273feb"','note "exact packaged source 18c2d192e26cdb070e47ba1cd362d2953326ecac; candidate CI52351640059; prior separate controlled synthetic platform CI52353167136"')
 s=once(s,'step harness-unit-contract python3 -m unittest discover -s "$CI" -p \'test_*contract.py\'\nstep harness-package-identity-unit python3 -m unittest discover -s "$CI" -p \'test_package_stock_identity.py\'\n','')
 a=s.index('# Validate the exact official AMD64 Agent binary');b=s.index('STAGE=actual-install',a)
 s=s[:a]+'''# Only original stock v1.4.10 updater, default Pages, original signed trust.
step exact-clean-image-absent python3 "$TP819_OFFICIAL_SMOKE_HELPER" clean
step build-simulator env CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go -C "$REPO" build -trimpath -o "$BASE/private/simulator" raw-signed-monitor-simulator.go
chmod 755 "$BASE/private/simulator"
step start-simulator docker run -d --name "$TP819_PROJECT-simulator" --network "${TP819_PROJECT}_thingspanel_network" --ip 172.31.219.240 --user 65534:65534 --read-only --cap-drop ALL --security-opt no-new-privileges --mount "type=bind,source=$BASE/private/simulator,target=/app,readonly" --entrypoint /app alpine@sha256:bc21487101ae47172509130ee1092cc273a831968d64b617776d1f69c81e42ab
step start-official-agent python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate
grep -Fx 'PASS stock updater default Pages verified exact v111 signed catalog/signature/Agent; 95 entries, 94 retained, on-demand image absent' "$BASE/private/start-official-agent.log" >> "$E"
'''+s[b:]
 s=once(s,'"$CI/lab_install_p059.py"','"$CI/lab_install_official_p059.py"')
 needle='python3 "$CI/install_evidence.py" "$BASE/private/install.log" >> "$E"'
 s=once(s,needle,needle+'''
grep -E '^PASS official on-demand image absent (before install|with missing CIDR|after forbidden CIDRs)$' "$BASE/private/install.log" >> "$E" || true''')
 a=s.index('step actual-running-policy ');b=s.index('STAGE=actual-readback-unbind',a)
 s=s[:a]+'''step exact-production-running-policy python3 "$TP819_OFFICIAL_SMOKE_HELPER" running
grep -Fx 'PASS production image exact app bytes and 19 notices; no fixture CA mounts or trust override' "$BASE/private/exact-production-running-policy.log" >> "$E"
grep -Fx 'PASS exact on-demand signed v1.0.2 image and production environment, UID/GID, read-only rootfs, caps, no privilege, explicit fixture CIDR, 10s and health' "$BASE/private/exact-production-running-policy.log" >> "$E"
step exact-release-archive-byte-check python3 "$TP819_OFFICIAL_SMOKE_HELPER" archive
grep -Fx 'PASS exact public archive SHA256 1b96f062ea61c5be5df27a8a6375b32dac523b65a0c569c7f3ba27725d542652 size 6737920' "$BASE/private/exact-release-archive-byte-check.log" >> "$E"
step actual-tenant-discovery-bind python3 "$CI/p059_bind_official.py"
step refresh-broker-scope python3 tools/scope_sync.py once --stack-dir "$PWD"
'''+s[b:]
 s=once(s,'"$CI/readback.py" unbind','"$CI/readback_official.py" unbind')
 s=once(s,'(WARP4|WARP4DENY|WARP2WEM)','(WARP4|WARP2WEM)')
 a=s.index('step refresh-post-unbind-scope ');s=s[:a]+'''note 'PASS P059 OFFICIAL SIGNED DEFAULT PAGES raw exact production 1.0.2 on-demand and WARP4/WARP2WEM monitoring acceptance; separate prior CA derivative synthetic stop evidence is NOT raw signed control; hardware NOT tested'
'''
 for forbidden in ('lab-only-key','lab-sign-catalog','--trust-root','docker pull','docker tag','build-local-image','docker build','control_readback.py','control_after_unbind.py','fixture-ca','TLS bypass','SSL_CERT_FILE','package_stock_identity.py'):
  assert forbidden not in s,forbidden
 out.write_text(s)
if __name__=='__main__':generate(*map(pathlib.Path,sys.argv[1:]))
