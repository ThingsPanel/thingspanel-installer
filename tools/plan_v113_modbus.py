"""Exact single-target Modbus 1.0.4 review plan; no network, signing or CLI."""
import copy,time
from pathlib import Path
from build_connector_catalog import require,digest,image_metadata
import plugin_catalog,plugin_bundle
import replace_modbus_v103_catalog as prior
import plan_control_v106_catalog as shared
from plan_v112_p041 import read_exact
ROOT=Path(__file__).resolve().parents[1];PACK=ROOT/'packaging'
PRE=PACK/'v113-modbus-public-prelock.json';PRE_SHA='0a6b116711db0449cdcd89bffba235015bfeed708ac5cb8cda4d2ff454f1fefa'
OLD='plugin-connectors-v1.0.12'; OLD_VERSION='1.6.8';OLD_ID=501707159;OLD_TARGET='c32e345158782c95eb8b376a9e9e23c24f2bba13'
TAG='plugin-connectors-v1.0.13'; VERSION='1.6.9';ID='modbus';REPO='ThingsPanel/modbus-protocol-plugin'
SOURCE='105d44d8ff61e77c9dac24293d8685eef4713d48';TREE='4b2e868bb93d9724c71a5b05045fdfecf402e062';MERGE='b6a7c6414e7343488949538176f46b2fcf072eda'
HEAD='844f61da9b4ff1a06b7f3f10590e6c9c901ee43a';RUN=52422771540;ATTEMPT=1
ARCHES=prior.ARCHES;STORES=prior.STORES;TRUST=prior.TRUST
READ_PASS=['PASS install-candidate exact-image','PASS RTU bad-crc-invalid-no-current-or-history','PASS RTU wrong-unit-invalid-no-current-or-history','PASS RTU recovery-history','PASS RTU cleanup','PASS TCP wrong-fc-invalid-no-current-or-history','PASS TCP wrong-unit-invalid-no-current-or-history','PASS TCP recovery-history','PASS TCP cleanup','PASS install-candidate cleanup']
CASES='RTU-valid-coil TCP-valid-coil RTU-valid-u16 TCP-valid-u16 RTU-valid-i32 TCP-valid-i32 TCP-matched-ack-no-application RTU-bad-ack-crc TCP-bad-ack-transaction TCP-bad-ack-echo RTU-bad-ack-exception TCP-bad-ack-empty RTU-no-wire-fc02 TCP-no-wire-fc04 TCP-no-wire-transform RTU-no-wire-fraction TCP-no-wire-overflow'.split()
FINAL='PASS synthetic legacy raw compatibility and ACK/measurement separation; NOT CE point authorization, real hardware, or official publication'
ALLOW={'version','source_commit','installer_commit','image_id','image_archive_sha256','image_archive_size'}
def validate_stock(lines):
    require('source '+HEAD in lines and 'PASS exact combined candidate source '+SOURCE in lines and not any(x.startswith(('FAIL ','FAIL_GATE ','FAIL_BINDING ')) for x in lines),'stock/source failure')
    require(all(x in lines for x in READ_PASS+[FINAL]) and all('PASS '+c+' legacy-compatibility-case-complete' in lines for c in CASES),'missing 17 cases/read gate')
    for c in CASES[:6]:require('PASS '+c+' one-exact-wire-write' in lines and 'PASS '+c+' matched-ack-and-independent-poll' in lines,'positive wire/poll absent')
    require('PASS '+CASES[6]+' matched-ack-no-applied-no-false-telemetry' in lines,'no-application proof absent')
    for c in CASES[7:12]:require('PASS '+c+' one-exact-wire-write' in lines and 'PASS '+c+' invalid-ack-driver-close-no-retry' in lines and 'PASS '+c+' invalid-ack-no-false-telemetry' in lines,'wrong ACK proof absent')
    for c in CASES[12:]:require('PASS '+c+' zero-wire-not-point-authorization' in lines,'zero wire proof absent')
def prelock():
    p=read_exact(PRE,PRE_SHA);b=p['baseline'];c=p['candidate'];files=c['evidence_sha256']
    require(p['schema']=='tp819-v113-modbus-public-prelock-v1' and b['release_id']==OLD_ID and b['release_target']==OLD_TARGET and b['tag']==OLD and b['catalog_version']==OLD_VERSION and b['catalog_count']==97 and b['public_metadata_verified'] is True,'real public predecessor identity drift')
    require(p['production_signing'] is False and p['market'] is False,'review-only prelock cannot authorize signing or market')
    page_pin=b['previous_default_pages_gate'];require(page_pin=={'sha256':'1246e019be639cc215d2311bdb82f08bd57c404433d2da91329db0cbe9a784ef','activation_commit':'cbaa35599f599a16648f22e0e529fbec76264425','deployment':8919565409,'deployment_status':26069421572},'actual Pages receipt pin drift')
    pages=read_exact(PACK/'v113-v112-default-pages-proof.json',page_pin['sha256'])
    require(pages['activation_commit']==page_pin['activation_commit'] and pages['deployment']==page_pin['deployment'] and pages['deployment_status']==page_pin['deployment_status'] and pages['deployment_conclusion']=='success' and pages['release_id']==OLD_ID and pages['catalog_source_commit']==OLD_TARGET and pages['release_tag']==OLD and pages['catalog_version']==OLD_VERSION and pages['entries']==97 and pages['prior_entries_unchanged']==95 and pages['prior_v111_public_release_unchanged'] is True and pages['official_root_signatures']==4,'actual Pages receipt mismatch')
    require(p['planned_scope']=={'replacements':[ID],'retained_entries':96,'resulting_entries':97,'retained_image_agent_assets':194,'new_image_assets':2,'new_catalog_signature_assets':8,'total_release_assets':204},'scope drift')
    e={n:read_exact(PACK/n,sha) if n.endswith('.json') else None for n,sha in files.items()}
    require(set(e)=={'v113-v112-public-proof.json','v113-modbus-handoff.json','v113-modbus-dual-archive-proof.json','v113-modbus-stock-acceptance.txt','v113-modbus-source-merge.json','v113-modbus-run-final.json','v113-modbus-artifact-metadata.json'},'exact evidence inventory')
    pub=e['v113-v112-public-proof.json'];h=e['v113-modbus-handoff.json'];m=e['v113-modbus-dual-archive-proof.json'];merge=e['v113-modbus-source-merge.json'];run=e['v113-modbus-run-final.json'];arts=e['v113-modbus-artifact-metadata.json'];stock=PACK/'v113-modbus-stock-acceptance.txt'
    require(pub['release_id']==OLD_ID and pub['target_commitish']==OLD_TARGET and pub['tag']==OLD and pub['public'] is True and pub['asset_count']==204 and pub['official_root_signatures']==4 and pub['all_asset_pins_match_private'] is True and b['public_proof_sha256']==files['v113-v112-public-proof.json'],'public v112 proof drift')
    require(c['id']==ID and c['version']=='1.0.4' and c['handoff_sha256']==files['v113-modbus-handoff.json'] and h['source_commit']==m['source_commit']==SOURCE and h['source_tree']==m['source_tree']==TREE and h['merged_main']==MERGE and h['workflow_head']==m['workflow_head']==HEAD and h['run_id']==m['run']==RUN and h['attempt']==ATTEMPT and h['amd64_stock_17_native_api_cases_pass'] is True and h['ce_point_authorization_proven'] is False and h['real_hardware_proven'] is False and h['official_signed'] is False and h['market'] is False,'candidate scope drift')
    require(merge['sha']==MERGE and merge['tree']['sha']==TREE and [v['sha'] for v in merge['parents']]==['f8a5aebddc6df3a679cfa93fd9325d524800a336',SOURCE] and h['source_merge_receipt_sha256']==files['v113-modbus-source-merge.json'],'matching source merge ancestry drift')
    require(set(h['architectures'])==set(m['architectures'])==set(ARCHES) and h['independent_archive_verification_sha256']==files['v113-modbus-dual-archive-proof.json'],'dual archive proof drift')
    require(run['conclusion']=='success' and run['status']=='completed' and run['event']=='push' and run['headSha']==HEAD and run['attempt']==ATTEMPT and h['actual_run_receipt_sha256']==files['v113-modbus-run-final.json'] and h['actual_artifact_metadata_sha256']==files['v113-modbus-artifact-metadata.json'],'exact push CI gate drift')
    require(len(arts['artifacts'])==4 and len(run['jobs'])==2,'exact two jobs/four artifacts required')
    for a in ARCHES:
        x=h['architectures'][a];require(all(x[k]==m['architectures'][a][k] for k in m['architectures'][a]),'candidate archive receipt mismatch')
        job=next(j for j in run['jobs'] if j['name'].startswith('candidate ('+a+','));require(job['databaseId']==x['job'] and job['conclusion']=='success' and job['status']=='completed','native job proof mismatch')
        for kind in ('candidate','proof'):
            v=next(q for q in arts['artifacts'] if q['name']==f'modbus-combined-{a}-{kind}-{RUN}-{ATTEMPT}');q=x[kind+'_artifact'];require(v['id']==q['id'] and v['digest']=='sha256:'+q['sha256'] and v['size_in_bytes']==q['size'] and v['expired'] is False,'artifact numeric ID/digest mismatch')
    prior.regular(stock);require(digest(stock)==files[stock.name]==h['architectures']['amd64']['acceptance_sha256'],'stock proof hash drift');validate_stock(set(stock.read_text().splitlines()))
    pins=b['all_prior_asset_pins'];require(len(pins)==len({v['asset_id'] for v in pins.values()})==204 and all(type(v['asset_id']) is int and v['asset_id']>0 and v['state']=='uploaded' for v in pins.values()),'actual prior asset ID inventory drift')
    require(len(pub['anonymous_public_files'])==8 and pub['anonymous_public_files']==pages['public_default_exact_live_files'],'public and actual default bytes differ')
    for n,v in pub['anonymous_public_files'].items():require({k:pins[n][k] for k in ('sha256','size')}==v,'public eight signed bytes metadata drift')
    verify_prior_raw(p,pub,pages)
    return p,h

def verify_prior_raw(p,pub,pages):
    raw=p['baseline']['previous_raw_stock_gates'];files=raw['evidence_sha256']
    require(raw['combined_receipt_sha256']=='21a579a1355181cdfab2704265232f9884151b19f778f4fc289b33898f407810' and raw['run']==52430215806 and raw['attempt']==1 and raw['head_sha']=='4b361d87e1d9fd6c0518f4eb61bc306a01f581f5' and raw['workflow']=='.github/workflows/tp819-v104-p001-official-smoke.yml','exact prior raw gate drift')
    require(set(files)=={'v113-v112-combined-raw-stock-proof.json','v113-v112-p011-raw-acceptance.txt','v113-v112-p041-raw-acceptance.txt','v113-v112-sdk-pages-proof.json'},'prior raw evidence inventory drift')
    combined=read_exact(PACK/'v113-v112-combined-raw-stock-proof.json',files['v113-v112-combined-raw-stock-proof.json']);sdk=read_exact(PACK/'v113-v112-sdk-pages-proof.json',files['v113-v112-sdk-pages-proof.json'])
    require(files['v113-v112-combined-raw-stock-proof.json']==raw['combined_receipt_sha256'] and combined['schema']=='tp819-v112-combined-default-stock-acceptance-v1' and combined['conclusion']=='success' and combined['run']==raw['run'] and combined['attempt']==raw['attempt'] and combined['workflow_head']==raw['head_sha'] and combined['release_id']==OLD_ID and combined['release_tag']==OLD and combined['catalog_version']==OLD_VERSION and combined['entries']==97 and combined['unchanged_prior_entries']==95 and combined['pages_main']==pages['activation_commit'] and combined['pages_deployment']==pages['deployment'] and combined['actual_default_activation_receipt_sha256']==files['v113-v112-sdk-pages-proof.json'] and combined['catalog_amd64_sha256']==pub['anonymous_public_files']['catalog-linux-amd64.json']['sha256'],'actual raw default identity drift')
    require(sdk['main']==pages['activation_commit'] and sdk['pages_deployment']==pages['deployment'] and sdk['default_files']==pages['public_default_exact_live_files'] and sdk['public_release_proof_sha256']==p['baseline']['public_proof_sha256'],'SDK default proof drift')
    require(set(combined['jobs'])=={'P011','P041'},'both actual prior jobs required')
    markers={'P011':'PASS P011 OFFICIAL SIGNED DEFAULT PAGES exact production 1.0.0 on-demand and three RSCP synthetic monitor usages; physical hardware NOT tested','P041':'PASS P041 OFFICIAL SIGNED DEFAULT PAGES raw exact production 1.0.0 on-demand and four-role/two-tenant synthetic monitoring acceptance; ordinary installed CA secret, no CA derivative; physical hardware NOT tested'}
    for task,j in combined['jobs'].items():
        path=PACK/f'v113-v112-{task.lower()}-raw-acceptance.txt';prior.regular(path);require(digest(path)==j['acceptance_sha256']==files[path.name] and j['conclusion']=='success' and j['physical_hardware']=='not tested' and j['market_status']=='not evaluated by this receipt','prior raw stock proof mismatch');lines=set(path.read_text().splitlines());require(markers[task] in lines and not any(x.startswith(('FAIL ','FAIL_GATE ')) for x in lines),'prior raw gate failed')
    return combined

def pins(p):return {n:{k:v[k] for k in ('sha256','size')} for n,v in p['baseline']['all_prior_asset_pins'].items()}
def chosen(h):return {plugin_bundle._release_image_name(ID,a):{k:x[m] for k,m in [('sha256','image_archive_sha256'),('size','image_archive_size')]} for a,x in h['architectures'].items()}
def baselines(p,trust,base_dir=ROOT/'plugins/connectors'):
    require(digest(trust)==TRUST,'wrong official trust root');old=pins(p);out={};order=None;expected=set()
    for a in ARCHES:
        classic=None
        for s in STORES:
            n=prior.catalog_name(a,s);file=base_dir/n
            for path in (file,Path(str(file)+'.sig')):prior.verify_asset(path,old[path.name]);expected.add(path.name)
            b=plugin_catalog.load_verified(file,trust);ids=[x['id'] for x in b['plugins']]
            require(b['release_tag']==OLD and b['version']==OLD_VERSION and b['target_platform']=='linux/'+a and b.get('image_store','classic')==s and len(ids)==len(set(ids))==97 and ids.count(ID)==1 and {'powerwall-local','e3dc-rscp-local'}<=set(ids),'wrong signed base')
            require(order is None or order==ids,'baseline ID ordering drift');order=ids
            agent='tp-agent-linux-'+a;expected.add(agent);require(old[agent]['sha256']==b['agent_sha256'],'Agent pin mismatch')
            identities=[]
            for e in b['plugins']:
                plugin_catalog.check_entry(e);name=plugin_bundle._release_image_name(e['id'],a);expected.add(name)
                require(e['image_archive_sha256']==old[name]['sha256'] and ('image_archive_size' not in e or e['image_archive_size']==old[name]['size']),'prior archive pin mismatch')
                if e['id']==ID:require(e['version']=='1.0.2' and e['source_commit']=='bc604b09f31aaeb49a4fe587094c11886f64614b' and e['entrypoint']=='/app/tp-plugin-modbus','prior Modbus identity mismatch')
                identities.append({k:v for k,v in e.items() if k!='image_id'})
            require(classic is None or classic==identities,'classic/containerd base differs beyond image ID');classic=identities;plugin_catalog.validate_catalog_bundle(b);out[a,s]=b
    require(set(old)==expected and len(expected)==204,'exact baseline asset set required');return out

def retained(p,h):
    new=chosen(h);old={n:v for n,v in pins(p).items() if n.endswith('.tar') or n.startswith('tp-agent-linux-')}
    require(len(old)==196 and len(new)==2 and set(new)<=set(old),'wrong replacement scope');out={n:v for n,v in old.items() if n not in new};require(len(out)==194,'exact 194 retained binaries');return out

def image_inputs(p,h):return {**retained(p,h),**chosen(h)}
def verify_candidate(h,images):
    for a,im in h['architectures'].items():
        name=plugin_bundle._release_image_name(ID,a);path=images/name
        meta=image_metadata(path,a,ID,entrypoint='/app/tp-plugin-modbus',repo_tag=f'thingspanel/modbus-managed:1.0.4-tp819-ci-{RUN}-{ATTEMPT}-{a}',managed_repositories=True)
        require(all(meta[k]==im[k] for k in meta),'candidate actual archive mismatch')
def verify_inputs(p,h,images):
    prior.directory(images);expected=image_inputs(p,h);require({x.name for x in images.iterdir()}==set(expected),'exact image/Agent inputs required')
    for n,pin in expected.items():prior.verify_asset(images/n,pin)
    verify_candidate(h,images)
def planned(bases,h,revision,published):
    require(prior.hex40(revision) and type(published)is int and max(c['published_at'] for c in bases.values())<published<=int(time.time())<min(c['expires_at'] for c in bases.values()),'invalid reviewed installer revision/catalog time')
    result={}
    for (a,s),old in bases.items():
        c=copy.deepcopy(old);ids=[x['id'] for x in c['plugins']];require(len(ids)==len(set(ids))==97 and ids.count(ID)==1,'wrong target inventory');i=ids.index(ID);base=old['plugins'][i];e=c['plugins'][i];im=h['architectures'][a]
        require(base['version']=='1.0.2' and base['source_commit']=='bc604b09f31aaeb49a4fe587094c11886f64614b','prior Modbus source drift')
        e.update(version='1.0.4',source_commit=SOURCE,installer_commit=revision,image_id=im['manifest_id'] if s=='containerd' else im['image_id'],image_archive_size=im['image_archive_size'],image_archive_sha256=im['image_archive_sha256'])
        require({k for k in set(e)|set(base) if e.get(k)!=base.get(k)}<=ALLOW and all(c['plugins'][j]==v for j,v in enumerate(old['plugins']) if j!=i),'non-target metadata changed')
        plugin_catalog.check_entry(e);c.update(version=VERSION,release_tag=TAG,published_at=published,expires_at=min(x['expires_at'] for x in bases.values()));plugin_catalog.validate_catalog_bundle(c);result[a,s]=c
    return result

def verify_output(out,bases,h,revision,trust=None):
    prior.directory(out);names={prior.catalog_name(a,s) for a in ARCHES for s in STORES}
    if trust is not None:names|={n+'.sig' for n in list(names)}
    require({x.name for x in out.iterdir()}==names,'wrong exact catalog/signature set')
    stamp=shared.strict_json(out/prior.catalog_name(ARCHES[0],STORES[0]))['published_at']
    for (a,s),c in planned(bases,h,revision,stamp).items():
        p=out/prior.catalog_name(a,s);prior.regular(p);require(p.read_bytes()==prior.render(c),'catalog differs beyond reviewed transformation')
        if trust is not None:require(plugin_catalog.load_verified(p,trust)==c,'signed catalog mismatch')
