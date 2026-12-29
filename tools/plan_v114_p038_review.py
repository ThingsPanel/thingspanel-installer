"""P038 personal-owner only additive v114 preview from actual public v113. No signer/network/CLI.
The live v113 default/stock predecessor receipts and exact optional P014 corrected nonroot
package are deliberately not assumed. This review module cannot authorize a draft.
"""
import copy,hashlib,time
from pathlib import Path
from build_connector_catalog import require,digest,image_metadata
import plugin_catalog,plugin_bundle,tp819_v104_catalog as v104
import replace_modbus_v103_catalog as prior
import plan_control_v106_catalog as shared
from plan_v112_p041 import read_exact
ROOT=Path(__file__).resolve().parents[1];PACK=ROOT/'packaging';PRE=PACK/'v114-p038-public-prelock.json';PRE_SHA='a465c3f8396c68118174428c472bb4fa5135f95eb192fb89300afbf7e9e10074'
OLD='plugin-connectors-v1.0.13';OLD_VERSION='1.6.9';OLD_ID=501755422;OLD_TARGET='037dc1d01694783576a6572280736a0bc8cf1de0'
TAG='plugin-connectors-v1.0.14';VERSION='1.6.10';ID='pleos-cloud';SOURCE='e8c0e8c3b74d0ee69fec4229a46a6761126aaca6';REPO='ThingsPanel/thingspanel-connector-pleos-cloud';INDEX='ghcr.io/thingspanel/thingspanel-connector-pleos-cloud@sha256:74c3fd23c066d6dbfe2806e3088f6539eb4b5e2bd52d8b91ab51505c74a5bd00'
HAND_SHA='1a81aacadcbc2ab116bcee86768d2405ff7643f1f5232eaa8ec09d0b0e7df850';ARCHES=prior.ARCHES;STORES=prior.STORES;TRUST=prior.TRUST
RAW_MARK='PASS GATE exact raw packaged image healthy and zero upstream without fixture trust'
FIXTURE_MARKS=['PASS fixture-only CA and normal TLS hostname verification; no production CA or endpoint changes','PASS GATE exact packaged app digest in actual runtime','PASS GATE signed catalog secret field contract and opt-out installation refused','PASS GATE actual rootless runtime with secret injection and no pre-access upstream','PASS GATE six fresh actual current measurements','PASS GATE six actual history measurements','PASS GATE foreign tenant no current data','PASS GATE independent fixture status count and zero mutations','PASS GATE owner unbound access revoked and no later upstream','PASS GATE actual backend Agent logs contain no fixture secrets']
OWNER_FIELDS={'PLEOS_OWNER_BRAND','PLEOS_OWNER_CLIENT_ID_SECRET','PLEOS_OWNER_CLIENT_SECRET','PLEOS_OWNER_VIN_SECRET','PLEOS_OWNER_REFERENCE_SECRET','PLEOS_OWNER_TENANT_ID','PLEOS_PRIVATE_PROTOTYPE'}
SECRET_FIELDS={'PLEOS_OWNER_CLIENT_ID_SECRET','PLEOS_OWNER_CLIENT_SECRET','PLEOS_OWNER_VIN_SECRET','PLEOS_OWNER_REFERENCE_SECRET'}

def validate_template(t):
    require(t['id']==ID and t['version']=='0.1.0' and t['kind']=='service' and t['delivery']=='on-demand' and t['entrypoint']=='/app' and t['args']==[] and t['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'} and t['health']=={'port':9001,'path':'/health'},'P038 service contract drift')
    require(t['env']==['CONNECTOR_SERVICE_IDENTIFIER=pleos-cloud','CONNECTOR_INSTANCE_ID=pleos-cloud-1','THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883','SERVICE_SYNC_INTERVAL=10s'],'fixed runtime environment drift')
    u=t['env_user'];require(set(u)==OWNER_FIELDS and all(v['required'] is True and 'default' not in v and v['secret'] is (k in SECRET_FIELDS) for k,v in u.items()),'owner required secret/no-default contract drift')
    require(u['PLEOS_OWNER_BRAND']['pattern']=='hyundai|kia|genesis' and u['PLEOS_PRIVATE_PROTOTYPE']['pattern']=='owner-self-hosted' and u['PLEOS_OWNER_VIN_SECRET']['pattern']=='[A-HJ-NPR-Z0-9]{17}' and u['PLEOS_OWNER_REFERENCE_SECRET']['pattern']=='[0-9a-f]{64}' and u['PLEOS_OWNER_TENANT_ID']['pattern']=='[A-Za-z0-9_-]{1,128}','owner single private scope drift')
    v=t['platform'];require(v['binding']=='none' and v['service_identifier']==v['network_alias']==ID and v['http_port']==9001 and v['service_plugin']['service_type']==2 and v['service_plugin']['config']=={'sub_topic_prefix':'plugin/pleos-cloud/','http_address':'{alias}:{http_port}'},'native service identity drift')

def validate_stock(text,markers):
    lines=set(text.splitlines());require(all(m in lines for m in markers) and not any(x.startswith(('FAIL ','FAIL_GATE ')) for x in lines),'P038 exact synthetic proof incomplete')

def prelock():
    p=read_exact(PRE,PRE_SHA);b=p['baseline'];c=p['candidate'];f=c['evidence_sha256']
    require(p['schema']=='tp819-v114-p038-additive-public-prelock-v1' and b['release_id']==OLD_ID and b['tag']==OLD and b['catalog_version']==OLD_VERSION and b['target_commitish']==OLD_TARGET and b['asset_count']==204 and b['entries']==97,'actual public predecessor identity drift')
    require(p['optional_p014_replacement'] is None and p['signing_authorized'] is False and p['market'] is False,'review-only scope/predecessor HOLD drift')
    require(p['planned_scope']=={'additions':[ID],'replacement_ids':[],'retained_entries':97,'resulting_entries':98,'retained_image_agent_assets':196,'new_image_assets':2,'new_catalog_signature_assets':8,'total_release_assets':206},'scope drift')
    pub=read_exact(PACK/'v114-v113-public-proof.json',f['v114-v113-public-proof.json']);require(pub['release_id']==OLD_ID and pub['target_commitish']==pub['actual_tag_ref']==OLD_TARGET and pub['tag']==OLD and pub['catalog_version']==OLD_VERSION and pub['public'] is True and pub['asset_count']==204 and pub['entries']==97 and pub['official_root_signatures']==4 and b['public_proof_sha256']==f['v114-v113-public-proof.json'],'actual v113 proof drift')
    page=b['default_activation_receipt'];require(page=={'sha256':'e13b7f709dc857b65b13b30282bad8325797c7c834f612112ec8d96f19591747','activation_commit':'89d566ce1d0b311378aef88dd536bbc34f2dd3a4','deployment':8920573228,'deployment_status':26072827827},'exact actual v113 default proof pin drift')
    pg=read_exact(PACK/'v114-v113-default-pages-proof.json',page['sha256']);require(pg['activation_commit']==page['activation_commit'] and pg['deployment']==page['deployment'] and pg['deployment_status']==page['deployment_status'] and pg['deployment_conclusion']=='success' and pg['catalog_source_commit']==OLD_TARGET and pg['catalog_version']==OLD_VERSION and pg['release_id']==OLD_ID and pg['release_tag']==OLD and pg['entries']==97 and pg['only_replacement']=='modbus' and pg['official_root_signatures']==4 and pg['prior_entries_unchanged']==96 and pg['prior_image_agent_assets_unchanged']==194 and pg['prior_v112_public_release_unchanged'] is True and pg['public_default_exact_live_files']==pub['anonymous_public_signed_files'] and pg['raw_default_stock_gate']=='not tested in this receipt','actual default scope drift')
    verify_predecessor_raw(p,pub,pg)
    h=read_exact(PACK/'v114-p038-handoff.json',HAND_SHA);t=read_exact(PACK/'v114-p038-source-template.json',f['v114-p038-source-template.json']);preflight=read_exact(PACK/'v114-p038-preflight.json',f['v114-p038-preflight.json']);v=read_exact(PACK/'v114-p038-image-verifier.json',f['v114-p038-image-verifier.json'])
    require(c['id']==h['id']==ID and c['version']==h['version']=='0.1.0' and c['task']==h['task']=='P038' and c['handoff_sha256']==HAND_SHA and c['owner_personal_only'] is True and c['market_authorized'] is False and h['source_commit']==v['source']==SOURCE and h['repository']==REPO and h['public_index']==v['image']==INDEX and h['source_template_sha256']==f['v114-p038-source-template.json'],'P038 candidate immutable identity drift')
    require(t==h['source_template']==h['template']==preflight['template'] and hashlib.sha256(shared.jbytes(t)).hexdigest()==h['template_sha256']==h['production_template_sha256'] and h['preflight_sha256']==f['v114-p038-preflight.json'],'source raw/canonical template mismatch');validate_template(t)
    require(set(h['images'])==set(ARCHES) and h['anonymous_registry_evidence_sha256']==h['preflight_sha256'] and h['read_only_verification_evidence']['candidate_evidence_sha256']==f['v114-p038-image-verifier.json'],'exact original image evidence drift')
    for key,n,markers in [('technical_acceptance_evidence','v114-p038-source-stock.txt',FIXTURE_MARKS[2:]),('packaged_stock_raw_evidence','v114-p038-raw-stock.txt',[RAW_MARK]),('packaged_stock_acceptance_evidence','v114-p038-fixture-stock.txt',FIXTURE_MARKS)]:
        path=PACK/n;prior.regular(path);require(digest(path)==f[n]==h[key]['acceptance_sha256'],'P038 exact stock acceptance hash drift');validate_stock(path.read_text(),markers)
    manifest=read_exact(PACK/'v114-p038-manifest-HOLD.json',f['v114-p038-manifest-HOLD.json']);hold=read_exact(PACK/'v114-p038-market-HOLD-receipt.json',f['v114-p038-market-HOLD-receipt.json']);schema=read_exact(PACK/'v114-p038-schema-receipt.json',f['v114-p038-schema-receipt.json'])
    require(manifest['plugin_id']==ID and manifest['version']=='0.1.0' and manifest['repository_url']=='https://github.com/'+REPO and manifest['image']==INDEX and manifest['documentation_url']==manifest['repository_url']+'/blob/282681f0865352bacfb31f4bb54fefcb7cd33ecf/README.md' and manifest['license']=='Apache-2.0' and set(manifest['architectures'])==set(ARCHES) and 'status' not in manifest,'actual market-HOLD content identity drift')
    require(hold['manifest_sha256']==schema['manifest_sha256']==f['v114-p038-manifest-HOLD.json'] and hold['state'].startswith('HOLD_') and hold['cover_sha256']=='329a426d90fa108c31e1aa12fb7178e3c249e18fffaa6d4c2326531b486f4660' and hold['production_source']==SOURCE and schema['result']=='PASS' and schema['remote_calls']==0 and hold['docs']['actual_public_documentation_url']==manifest['documentation_url'] and hold['docs']['owner_key_lifecycle_docs']['actual_merge']=='282681f0865352bacfb31f4bb54fefcb7cd33ecf' and hold['docs']['owner_key_lifecycle_docs']['anonymous_readme_sha256']=='a35cac4713e245790b8e8696448ffba848ef25608ef7b0484a09f281c885c6fd','market content HOLD/schema drift')
    require(hold['actual_raw_stock']['acceptance_sha256']==h['packaged_stock_raw_evidence']['acceptance_sha256'] and hold['actual_ca_only_stock']['acceptance_sha256']==h['packaged_stock_acceptance_evidence']['acceptance_sha256'],'market HOLD stock evidence drift')
    pins0=b['all_prior_asset_pins'];require(len(pins0)==len({v['asset_id'] for v in pins0.values()})==204 and all(v['state']=='uploaded' and type(v['asset_id']) is int and v['asset_id']>0 for v in pins0.values()),'actual old inventory drift');return p,h,t

def verify_predecessor_raw(p,pub,pg):
    raw=p['baseline']['raw_default_stock_receipt'];files=raw['evidence_sha256']
    require(raw['sha256']=='5054d0a24bbec4afd57c0464f3cde952b5be64e3f12e7a074f883f5b4869e35c' and raw['run']==52438830704 and raw['attempt']==1 and raw['head_sha']=='7e1faa228c5f1af1868d50b4a67eb6116fbf25be' and raw['workflow']=='.github/workflows/tp819-official-default-modbus-v113.yml' and raw['repository']=='ThingsPanel/modbus-protocol-plugin','actual predecessor raw gate pin drift')
    require(set(files)=={'v114-v113-raw-combined-proof.json','v114-v113-modbus-fresh-acceptance.txt','v114-v113-modbus-reapply-acceptance.txt'} and files['v114-v113-raw-combined-proof.json']==raw['sha256'],'raw evidence inventory drift');x=read_exact(PACK/'v114-v113-raw-combined-proof.json',raw['sha256'])
    require(x['schema']=='tp819-v113-modbus-official-default-stock-receipt-v1' and x['run_id']==raw['run'] and x['run_attempt']==raw['attempt'] and x['head_sha']==raw['head_sha'] and x['repo']==raw['repository'] and x['conclusion']=='success' and x['event']=='push' and x['release_id']==OLD_ID and x['release_tag']==OLD and x['catalog_version']==OLD_VERSION and x['catalog_entries']==97 and x['retained_entries']==96 and x['source_commit']=='105d44d8ff61e77c9dac24293d8685eef4713d48' and x['plugin_version']=='1.0.4','actual Modbus raw identity scope drift')
    require(x['production_default_commit']==pg['activation_commit'] and x['deployment_id']==pg['deployment'] and x['deployment_status_id']==pg['deployment_status'] and x['production_pages_run']==pg['automatic_pages_run'] and x['public_release_proof_sha256']==p['baseline']['public_proof_sha256'] and x['default_live_independent_proof_sha256']==p['baseline']['default_activation_receipt']['sha256'] and x['catalog_sha256']==pub['anonymous_public_signed_files']['catalog-linux-amd64.json']['sha256'] and x['signature_sha256']==pub['anonymous_public_signed_files']['catalog-linux-amd64.json.sig']['sha256'] and x['amd64_archive_sha256']==pub['anonymous_public_original_archives']['modbus-image-linux-amd64.tar']['sha256'],'actual raw/default/public identity drift')
    require(set(x['jobs'])=={'fresh','reapply'} and len(x['limitations'])==6 and 'legacy raw command compatibility, not CE point ACL' in x['limitations'] and 'managed configuration reapply, not automatic UI upgrade' in x['limitations'],'raw/reapply scope drift')
    from plan_v113_modbus import CASES
    common=['PASS RTU bad-crc-invalid-no-current-or-history','PASS RTU wrong-unit-invalid-no-current-or-history','PASS TCP wrong-fc-invalid-no-current-or-history','PASS TCP wrong-unit-invalid-no-current-or-history','PASS original signed default Modbus preload and isolated platform fixture; managed reapply is not automatic UI upgrade; no physical or point-ACL claim']
    for k,j in x['jobs'].items():
        f=PACK/f'v114-v113-modbus-{k}-acceptance.txt';prior.regular(f);require(digest(f)==files[f.name]==j['acceptance_sha256'] and j['outcome']=='success','exact predecessor artifact acceptance bytes drift');lines=set(f.read_text().splitlines());markers=common+['source '+raw['head_sha'],'PASS official-default '+k+'-complete'];markers+=['PASS official-default-v113-signed-preload']+['PASS '+c+' legacy-compatibility-case-complete' for c in CASES] if k=='fresh' else ['PASS reapply old-version','PASS reapply official-default-v113-signed-preload','PASS reapply new-version','PASS RTU preserved-history','PASS TCP preserved-history','PASS reapply representative-new-rw-binding'];require(all(m in lines for m in markers) and not any(z.startswith(('FAIL ','FAIL_GATE ')) for z in lines),'actual raw predecessor gate incomplete')
    return x

def pins(p):return {n:{k:v[k] for k in ('sha256','size')} for n,v in p['baseline']['all_prior_asset_pins'].items()}
def chosen(h):return {v['release_asset']:{'sha256':v['image_archive_sha256'],'size':v['image_archive_size']} for v in h['images'].values()}
def baselines(p,trust,base_dir):
    require(digest(trust)==TRUST,'official root mismatch');old=pins(p);out={};order=None;expected=set()
    for a in ARCHES:
        classic=None
        for s in STORES:
            n=prior.catalog_name(a,s);f=base_dir/n
            for q in (f,Path(str(f)+'.sig')):prior.verify_asset(q,old[q.name]);expected.add(q.name)
            b=plugin_catalog.load_verified(f,trust);ids=[x['id'] for x in b['plugins']];require(b['release_tag']==OLD and b['version']==OLD_VERSION and b['target_platform']=='linux/'+a and b.get('image_store','classic')==s and len(ids)==len(set(ids))==97 and ID not in ids,'actual signed v113 public baseline identity')
            require(order is None or order==ids,'baseline ordering drift');order=ids
            agent='tp-agent-linux-'+a;expected.add(agent);require(old[agent]['sha256']==b['agent_sha256'],'Agent pin drift');identities=[]
            for e in b['plugins']:
                plugin_catalog.check_entry(e);name=plugin_bundle._release_image_name(e['id'],a);expected.add(name);require(e['image_archive_sha256']==old[name]['sha256'] and ('image_archive_size' not in e or e['image_archive_size']==old[name]['size']),'prior archive pin drift')
                if e['id']=='modbus':require(e['version']=='1.0.4' and e['source_commit']=='105d44d8ff61e77c9dac24293d8685eef4713d48','new Modbus predecessor must be retained')
                identities.append({k:v for k,v in e.items() if k!='image_id'})
            require(classic is None or classic==identities,'classic/containerd differs beyond ID');classic=identities;plugin_catalog.validate_catalog_bundle(b);out[a,s]=b
    require(set(expected)==set(old) and len(expected)==204,'wrong complete previous inventory');return out

def require_p014_absent(optional):
    require(optional is None,'HOLD P014 corrected exact nonroot original dual archives + actual stock and root-reviewed replacement pins absent; cannot include')
def publication_gate(p):
    require(p['baseline']['default_activation_receipt'] is not None and p['baseline']['raw_default_stock_receipt'] is not None,'HOLD actual v113 default activation and raw stock gate not yet bound')
    require(False,'HOLD no final independent root draft/signing authorization')
def image_inputs(p,h,optional=None):
    require_p014_absent(optional);old={n:v for n,v in pins(p).items() if n.endswith('.tar') or n.startswith('tp-agent-linux-')};new=chosen(h);require(len(old)==196 and len(new)==2 and not set(old)&set(new),'wrong append asset scope');return {**old,**new}
def verify_candidate(h,images):
    for a,im in h['images'].items():
        f=images/im['release_asset'];meta=image_metadata(f,a,ID,repo_tag=im['repo_tag']);require(all(meta[k]==im[k] for k in meta),'exact P038 archive mismatch');v104.verify_candidate_archive(h,a,f);require(shared.app_digest(f)==im['app_sha256'],'original P038 app mismatch')
def planned(bases,h,t,revision,published,optional=None):
    require_p014_absent(optional);validate_template(t);require(t==h['template'] and prior.hex40(revision) and type(published)is int and max(c['published_at'] for c in bases.values())<published<=int(time.time())<min(c['expires_at'] for c in bases.values()),'reviewed template/revision/time mismatch');out={}
    for (a,s),old in bases.items():
        c=copy.deepcopy(old);e=copy.deepcopy(t);im=h['images'][a];e.update(image_id=im['manifest_id'] if s=='containerd' else im['image_id'],image_platform='linux/'+a,image_archive_sha256=im['image_archive_sha256'],image_archive_size=im['image_archive_size'],source_commit=SOURCE,installer_commit=revision);plugin_catalog.check_entry(e);c['plugins'].append(e);require(c['plugins'][:97]==old['plugins'] and len(c['plugins'])==len({v['id'] for v in c['plugins']})==98,'append changed prior entries');c.update(version=VERSION,release_tag=TAG,published_at=published,expires_at=min(x['expires_at'] for x in bases.values()));plugin_catalog.validate_catalog_bundle(c);out[a,s]=c
    return out
