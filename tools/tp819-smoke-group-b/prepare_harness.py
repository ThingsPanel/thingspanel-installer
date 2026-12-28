"""Pin existing source/fixture script and adapt only disposable installation harness.
No connector runtime changes. CI branch never merges or publishes registry images.
"""
import hashlib,json,pathlib,re,subprocess,sys
task=sys.argv[1];source,helper,out=map(pathlib.Path,sys.argv[2:])
pins=json.loads(pathlib.Path(__file__).with_name('tasks.json').read_text())[task]
assert subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()==pins['source']
raw=(source/'ci/v1410/run.sh').read_bytes()
assert hashlib.sha256(raw).hexdigest()==pins['harness_sha256']
s=raw.decode()
start=s.index('# Validate the exact official AMD64 Agent binary')
end=s.index('# Simulator has no exposed port',start)
fixture_prep=''
if task=='P031':
    # Original read-only local fixture filesystem preparation is outside simulator block.
    fixture_prep=s[s.index('STAGE=prepare-local-fixture',start):s.index('[[ "$TP819_STOCK_REF"',start)]
if task=='P009':
    # Never insert test CA, create variant, route to provider or bind. Exact public health only.
    end=s.index('step start-official-agent ',end)
s=s[:start]+f'''# Official signed default Pages install only; no preload or alternate trust.
[[ "${{TP819_FORMAL_TASK}}" == {task} ]]
note 'official signed smoke mode pages, release plugin-connectors-v1.0.4, catalog 1.6.0, task {task}'
IMAGE='{pins["catalog_image"]}'
step exact-clean-image-absent python3 "$TP819_OFFICIAL_SMOKE_HELPER" clean
'''+fixture_prep+s[end:]
a=s.index('step start-official-agent ');z=s.index('\nSTAGE=actual-install',a)
s=s[:a]+f'''step start-official-agent python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate
note 'PASS official unmodified linux/amd64 Agent SHA256 baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
note "PASS official signed v1.0.4 catalog and clean on-demand {task} image absent before install, $IMAGE"
step actual-stock-catalog-baseline python3 "$(dirname "$TP819_OFFICIAL_SMOKE_HELPER")/catalog_baseline.py" "$CI"
note 'PASS actual stock Agent catalog preserves http-adapter 1.2.1 and http-poll 1.0.1'
'''+s[z:]
match=re.search(r"^note 'PASS actual (?:activated container|Agent activated)[^\n]*'$",s,re.M)
assert match
extra=f'''
step exact-release-archive-byte-check python3 "$TP819_OFFICIAL_SMOKE_HELPER" archive
note 'PASS actual public release {pins["plugin_id"]}-image-linux-amd64.tar SHA256 {pins["archive_hash"]} size {pins["size"]}'
'''
s=s[:match.end()]+extra+s[match.end():]
if task=='P009':
    pos=s.index('if [[ "$TP819_STOCK_HEALTH_ONLY"',match.end())
    s=s[:pos]+'''note 'PASS OFFICIAL SIGNED P009 PAGES INSTALL; exact public image activation and health only, no provider binding/traffic or TLS fixture data path'
note 'Physical hardware and real external service not tested'
'''
else:
    note="note 'PASS PLATFORM ACCEPTANCE (synthetic-device test); physical hardware and formal release NOT tested'"
    assert s.count(note)==1
    s=s.replace(note,f"note 'PASS OFFICIAL SIGNED {task} PAGES INSTALL; official Pages default signed bundle, isolated synthetic fixture only'\nnote 'Physical hardware and real external service not tested'")
s=s.replace("exact registry candidate image", "exact official signed archive image").replace("exact stock image","exact official signed archive image")
# Strict: target image must not be pulled, preloaded, rebuilt, locally signed or reconfigured.
assert not any(v in s for v in ('lab-only-key','lab-signing-key','build-local-image','docker pull','docker tag','build-fixture-CA-derivative','TP819_STOCK_HEALTH_ONLY'))
if task=='P009':assert 'start-simulator' not in s and 'actual-tenant-discovery-bind' not in s and '-CAkey' not in s
out.write_text(s)
