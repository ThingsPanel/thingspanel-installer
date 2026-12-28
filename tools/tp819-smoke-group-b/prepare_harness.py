"""Pin exact existing fixture scripts; replace only lab image/trust block with official updater."""
import hashlib,json,pathlib,sys,subprocess
source,helper,out=map(pathlib.Path,sys.argv[1:4]); task=sys.argv[4]
p=json.loads(helper.with_name('pins.json').read_text())[task]
assert subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()==p['fixture']
raw=(source/'ci/v1410/run.sh').read_bytes(); assert hashlib.sha256(raw).hexdigest()==p['harness_sha256']; s=raw.decode(); a=s.index('# Validate the exact official AMD64 Agent binary'); b=s.index('# Simulator has no exposed port',a)
# P036 runs only exact activation/health. No test CA and no provider requests in Pages job.
replacement=f'''# Actual public Pages official signed clean on-demand release only.
note 'official Pages signed release plugin-connectors-v1.0.4 catalog 1.6.0; approved source {p['source_commit']}'
IMAGE='{p['image_id']}'
step exact-clean-image-absent python3 "$TP819_OFFICIAL_SMOKE_HELPER" clean
'''
s=s[:a]+replacement+s[b:]
a=s.index('step start-official-agent '); b=s.index('\nSTAGE=actual-install',a)
if task=='P036':
    a=s.index('# Simulator has no exposed port'); s=s[:a]+s[b:]; a=s.index('\nSTAGE=actual-install'); b=a
else:
    pass
s=s[:a]+'''step start-official-agent python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate
note 'PASS official unmodified linux/amd64 Agent SHA256 baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
note "PASS signed official Pages catalog and clean on-demand image absent before install, $IMAGE"
step actual-stock-catalog-baseline python3 "$(dirname "$TP819_OFFICIAL_SMOKE_HELPER")/../tp819-smoke/catalog_baseline.py" "$CI"
'''+s[b:]
needle=next(x for x in s.splitlines() if x.startswith("note 'PASS actual activated container"))
s=s.replace(needle,needle+f'''
step exact-release-archive-byte-check python3 "$TP819_OFFICIAL_SMOKE_HELPER" archive
note 'PASS release {p['id']}-image-linux-amd64.tar SHA256 {p['image_archive_sha256']} size {p['image_archive_size']}'
''')
if task=='P036':
 a=s.index('if [[ "$TP819_STOCK_HEALTH_ONLY" == 1 ]]');s=s[:a]+"note 'PASS OFFICIAL SIGNED P036 PAGES INSTALL AND HEALTH ONLY; no provider binding or real traffic; earlier fixture-CA derivative data acceptance separate'\n"
else:s=s.replace("note 'PASS PLATFORM ACCEPTANCE (synthetic-device test); physical hardware and formal release NOT tested'",f"note 'PASS OFFICIAL SIGNED {task} PAGES INSTALL; synthetic device only, no physical hardware'" )
s='\n'.join(x for x in s.splitlines() if not x.startswith('note "image mode: exact public test-only'))+'\n'
assert all(x not in s for x in ('lab-only-key','lab-signing-key','docker pull','build-fixture-CA-derivative','docker build','TP819_STOCK_HEALTH_ONLY'))
out.write_text(s)
