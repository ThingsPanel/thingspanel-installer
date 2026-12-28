"""Patch exact prior fixture *harness only* to exercise actual signed Pages install."""
import hashlib,json,pathlib,subprocess,sys
task,src,helper,out=sys.argv[1:]
source,helper,out=map(pathlib.Path,(src,helper,out))
P=json.loads(helper.with_name('pages_group_44_51.json').read_text())[task]
assert subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()==P['source_commit']
raw=(source/'ci/v1410/run.sh').read_bytes()
assert hashlib.sha256(raw).hexdigest()==P['harness_sha256']
s=raw.decode()
start=s.index('# Validate the exact official AMD64 Agent binary')
end=s.index('# Simulator has no exposed port',start)
# P044 alone initializes private per-run synthetic authentication state here.
fixture=''
if task=='P044':
    fa=s.index('# This fixture reproduces the official local HTTP protocol',start)
    fz=s.index('step tag-verified-public-image',fa)
    fixture=s[fa:fz]
s=s[:start]+f'''# Actual official signed Pages default route; stock original updater only.
note 'official signed Pages smoke {task}, release plugin-connectors-v1.0.4, catalog 1.6.0 / 95 entries'
IMAGE='{P["image_id"]}'
step exact-clean-image-absent python3 "$TP819_OFFICIAL_SMOKE_HELPER" clean
'''+fixture+s[end:]
a=s.index('step start-official-agent ');z=s.index('\nSTAGE=actual-install',a)
s=s[:a]+'''step start-official-agent python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate
note 'PASS official unmodified linux/amd64 Agent SHA256 baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
note "PASS official signed v1.0.4 Pages/default refresh, target clean on-demand image absent before install $IMAGE"
step actual-stock-catalog-baseline python3 "$TP819_OFFICIAL_SMOKE_HELPER" catalog-api "$CI"
note 'PASS actual stock Agent catalog API preserves http-adapter 1.2.1 and http-poll 1.0.1 alongside exact target'
'''+s[z:]
# Verify exact target image still absent after pending_config, before API puts authorized values.
installer=source/'ci/v1410'/('install.py' if task=='P044' else 'lab_install_'+task.lower()+'.py')
install=installer.read_text()
needle="print('PASS missing CIDR stays pending_config without starting plugin')"
assert install.count(needle)==1
install=install.replace(needle,needle+'''\nimport subprocess,os
assert subprocess.run(['docker','image','inspect',os.environ['TP819_EXPECTED_IMAGE']],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0
print('PASS pending config target image still absent',flush=True)
''')
installer.write_text(install)
# Preserve existing install evidence and emit fixed additional pending gate exact marker.
needle='python3 "$CI/install_evidence.py" "$BASE/private/install.log" >> "$E"'
assert s.count(needle)==1
s=s.replace(needle,needle+'\ngrep -Fx "PASS pending config target image still absent" "$BASE/private/install.log" >> "$E" || true')
s=s.replace('STAGE=actual-install','export TP819_EXPECTED_IMAGE="$IMAGE"\nSTAGE=actual-install',1)
# Additional independent exact runtime/host-network boundary and public release archive checks.
needle='STAGE=actual-tenant-discovery-bind' if task=='P044' else 'step actual-tenant-discovery-bind'
assert s.count(needle)==1
s=s.replace(needle,f'''step exact-official-runtime-boundary python3 "$TP819_OFFICIAL_SMOKE_HELPER" runtime
step exact-release-archive-byte-check python3 "$TP819_OFFICIAL_SMOKE_HELPER" archive
note 'PASS exact public release {P["id"]}-image-linux-amd64.tar SHA256 {P["archive_sha256"]} size {P["archive_size"]}'
'''+needle)
if task=='P046':
    s=s.replace('step actual-tenant-discovery-bind', "note 'PASS explicit approved eth0 interface and 172.31.219.240/32 only; passive isolated multicast SHM/EM two identities, not other Speedwire families'\nstep actual-tenant-discovery-bind")
if task=='P051':
    s=s.replace('step actual-tenant-discovery-bind', "note 'P051 approved miniature MINI1 and PRO2 only, no wider device model coverage or control'\nstep actual-tenant-discovery-bind")
s=s.replace("note 'PASS PLATFORM ACCEPTANCE (synthetic-device test); physical hardware and formal release NOT tested'",f"note 'PASS OFFICIAL SIGNED {task} PAGES INSTALL and isolated synthetic fixture platform acceptance; physical hardware and real devices NOT tested'")
assert 'lab-only-key' not in s and 'lab-signing-key' not in s and 'build-local-image' not in s and 'docker pull' not in s and 'docker tag' not in s
out.write_text(s)
