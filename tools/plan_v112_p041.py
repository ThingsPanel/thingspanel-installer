"""Exact P041 append-only review plan, using existing official validators; no signer/network."""
import copy,hashlib,json,time
from pathlib import Path
from build_connector_catalog import image_metadata,require,digest
import plugin_catalog,plugin_bundle,tp819_v104_catalog as v104
import replace_modbus_v103_catalog as prior
import plan_control_v106_catalog as shared
ROOT=Path(__file__).resolve().parents[1]
PACK=ROOT/'packaging'
PRE=PACK/'v112-p041-candidate-prelock.json'
PRE_SHA='25fd9d0a09ebafb1058e904533b44a84ecbfcec42f41c90890da02efbf8f82d6'
HAND=PACK/'v112-p041-handoff.json';HAND_SHA='ebc5ca57183a54cd6ef268e54381f3aeca36cf8339be1987c03bf8671e140a86'
MAN=PACK/'v112-p041-manifest-HOLD.json';MAN_SHA='e516b24db1ce13dd35680c6306837d7efd4c184532b6ae5f04e4839ebcd69a35'
REVIEW=PACK/'v112-p041-manifest-review-HOLD.json';REVIEW_SHA='47d45b2baa67cd90b5d71f61f4ceec5e942ff531f26009b4812324891cc80ead'
TEMPLATE=PACK/'v112-p041-source-template.exact.json';TEMPLATE_SHA='0e77f36525b48b246a4f8ed69f114e9512c6a0fbbc2ca33d7c2d27a42368b495'
ID='powerwall-local';REPO='ThingsPanel/thingspanel-connector-powerwall-local';SOURCE='9dff33be6d744d6ab78c3ec65fb2dd0852f66c47';TREE='bcdcbc6c9a7277de8287519dd151cfe7a374b15a'
INDEX='ghcr.io/thingspanel/thingspanel-connector-powerwall-local@sha256:f6cddb719ca50a47632498d274d9bd4843caa8ceeb21f4a5cfce7b3fa94b25ab'
OLD='plugin-connectors-v1.0.11';OLD_VERSION='1.6.7';OLD_ID=501359794;OLD_TARGET='457e09253880f945ea28ed414ee2d7983889eeb1'
TAG='plugin-connectors-v1.0.12';VERSION='1.6.8'
ARCHES=prior.ARCHES;STORES=prior.STORES;TRUST=prior.TRUST
# Optional second addition stays disabled until independently reviewed exact P011 archive+packaged-stock evidence exists.
P011_PRELOCK_SHA='711621f7eadfc0eaa18b78ac14c11b32dd5b63b0dec0633a5d42854102f8b31a'
def read_exact(path,sha):
    prior.regular(path);require(digest(path)==sha,'reviewed evidence bytes changed');return shared.strict_json(path)
def prelock():
    p=read_exact(PRE,PRE_SHA);h=read_exact(HAND,HAND_SHA);m=read_exact(MAN,MAN_SHA);review=read_exact(REVIEW,REVIEW_SHA);template=read_exact(TEMPLATE,TEMPLATE_SHA)
    b=p['baseline'];c=p['candidate']
    require(p['schema']=='tp819-P041-additive-candidate-prelock-v1' and b['release_id']==OLD_ID and b['tag']==OLD and b['catalog_version']==OLD_VERSION and b['release_target']==OLD_TARGET and b['asset_count']==200 and b['catalog_count']==95 and b['all_existing_entries_retained'] is True,'baseline identity drift')
    require(c['task']=='P041' and c['id']==ID and c['version']=='1.0.0' and c['repository']==REPO and c['source_commit']==SOURCE and c['source_tree']==TREE and c['public_index']==INDEX and c['handoff_sha256']==HAND_SHA and c['manifest_review_only_sha256']==MAN_SHA and c['manifest_review_receipt_sha256']==REVIEW_SHA,'candidate identity drift')
    require(c['images']==h['images'] and template==h['template'] and h['template_sha256']==c['source_template_sha256']==TEMPLATE_SHA,'source template/archive drift')
    require(m['plugin_id']==ID and m['version']=='1.0.0' and m['image']==INDEX and m['repository_url']=='https://github.com/'+REPO and m['documentation_url']==m['repository_url']+'/blob/'+SOURCE+'/README.md' and m['license']=='Apache-2.0' and set(m['architectures'])==set(ARCHES) and 'status' not in m,'manifest identity drift')
    hold=read_exact(PACK/'v112-p041-market-HOLD-evidence.json',c['canonical_HOLD_sha256']);schema_receipt=read_exact(PACK/'v112-p041-manifest-schema-receipt.json',c['schema_receipt_sha256'])
    require(review['canonical_HOLD_sha256']==c['canonical_HOLD_sha256'] and review['schema_receipt_sha256']==c['schema_receipt_sha256'] and hold['manifest_sha256']==schema_receipt['manifest_sha256']==MAN_SHA and schema_receipt['publisher_version']=='1.5.0' and schema_receipt['result']=='PASS' and schema_receipt['remote_calls']==0 and hold['platform_evidence']['official_signed_default_stock_gate'] is None and hold['platform_evidence']['packaged_stock_acceptance_sha256']==c['packaged_stock']['acceptance_sha256'],'canonical publisher receipt changed')
    require(review['schema']=='tp819-pre-release-manifest-review-v1' and review['authorization']=='manifest-review-only' and review['manifest_sha256']==MAN_SHA and review['source_commit']==SOURCE and review['plugin_id']==ID and review['version']=='1.0.0' and review['image']==INDEX and review['documentation_url']==m['documentation_url'] and review['cover_sha256']==c['cover_candidate']['sha256'] and review['market_status']=='HOLD' and review['market_receipt_id'] is None,'manifest review scope drift')
    require(set(p['planned_scope'])=={'modbus_replacement','additions','retained_entries','new_entries','resulting_entries','retained_image_agent_assets','new_image_assets','new_catalog_signature_assets','total_release_assets'} and p['planned_scope']=={'modbus_replacement':False,'additions':[ID],'retained_entries':95,'new_entries':1,'resulting_entries':96,'retained_image_agent_assets':192,'new_image_assets':2,'new_catalog_signature_assets':8,'total_release_assets':202},'append-only scope drift')
    return p,h,m,template
P011_ID='e3dc-rscp-local';P011_REPO='ThingsPanel/thingspanel-connector-e3dc-rscp-local'
P011_SOURCE='b21aec942fcf79e230434d751dc51767570a8187';P011_TREE='0991b17f0b62ea223090d369ddf4e4bef8108b5c'
P011_INDEX='ghcr.io/thingspanel/thingspanel-connector-e3dc-rscp-local@sha256:7221c0042f616b7de673dec44e3e0b44bfa521e033906bbf28017697b8243b9f'
def optional_p011(final_lock):
    requested=final_lock.get('p011_prelock_sha256')
    if requested is None:return None
    require(P011_PRELOCK_SHA is not None and requested==P011_PRELOCK_SHA,'HOLD optional P011 actual packaged-stock/archive/root-review prelock absent')
    p=read_exact(PACK/'v112-p011-candidate-prelock.json',requested);c=p['candidate']
    require(p['schema']=='tp819-v112-p011-append-prelock-v1' and p['baseline_release_id']==OLD_ID and c['id']==P011_ID and c['task']=='P011' and c['version']=='1.0.0' and c['repository']==P011_REPO and c['source_commit']==P011_SOURCE and c['source_tree']==P011_TREE and c['public_index']==P011_INDEX and c['free_meter_only'] is True,'wrong P011 narrow scope')
    h=read_exact(PACK/'v112-p011-handoff.json',c['handoff_sha256']);m=read_exact(PACK/'v112-p011-manifest-HOLD.json',c['manifest_sha256']);t=read_exact(PACK/'v112-p011-source-template.exact.json',c['source_template_sha256'])
    r=read_exact(PACK/'v112-p011-manifest-review-HOLD.json',c['manifest_review_sha256'])
    require(h['source_commit']==P011_SOURCE and h['public_index']==P011_INDEX and h['images']==c['images'] and h['template']==t and h['packaged_stock_acceptance_evidence']==c['packaged_stock_acceptance_evidence'],'P011 package/source evidence drift')
    require(m['plugin_id']==P011_ID and m['version']=='1.0.0' and m['image']==P011_INDEX and m['repository_url']=='https://github.com/'+P011_REPO and m['documentation_url']==m['repository_url']+'/blob/'+P011_SOURCE+'/README.md' and m['license']=='Apache-2.0' and set(m['architectures'])==set(ARCHES) and 'status' not in m,'P011 manifest identity')
    hold=read_exact(PACK/'v112-p011-market-HOLD-evidence.json',c['canonical_HOLD_sha256']);schema=read_exact(PACK/'v112-p011-manifest-schema-receipt.json',c['schema_receipt_sha256'])
    require(r['schema']=='tp819-pre-release-manifest-review-v1' and r['authorization']=='manifest-review-only' and r['manifest_sha256']==c['manifest_sha256'] and r['plugin_id']==P011_ID and r['source_commit']==P011_SOURCE and r['image']==P011_INDEX and r['documentation_url']==m['documentation_url'] and r['cover_sha256']==c['cover_sha256'] and r['canonical_HOLD_sha256']==c['canonical_HOLD_sha256'] and r['schema_receipt_sha256']==c['schema_receipt_sha256'] and r['market_status']=='HOLD' and r['market_receipt_id'] is None,'P011 root manifest HOLD review missing')
    require(hold['manifest_sha256']==schema['manifest_sha256']==c['manifest_sha256'] and schema['publisher_version']=='1.5.0' and schema['result']=='PASS' and schema['remote_calls']==0 and hold['platform_evidence']['official_signed_default_stock_gate'] is None and hold['platform_evidence']['packaged_stock_acceptance_sha256']==c['packaged_stock_acceptance_evidence']['acceptance_sha256'],'P011 publisher HOLD/schema proof mismatch')
    require(c['original_build_failure']['conclusion']=='failure','original verifier failure must remain recorded')
    stock=c['packaged_stock_acceptance_evidence'];require(stock['scope'] and stock['artifact_sha256'] and stock['production_source_commit']==P011_SOURCE and len(c['live_ci_proofs'])>=3 and c['source_proof_diffs'] and any(x['run']==stock['run'] and x['head_sha']==stock['harness_commit'] and x['artifact_id']==stock['artifact'] and x['artifact_sha256']==stock['artifact_sha256'] for x in c['live_ci_proofs']),'P011 actual packaged/source proof missing')
    return {'prelock':p,'handoff':h,'template':t}
def candidates(h,template=None,extra=None):
    return [(h,template)]+([(extra['handoff'],extra['template'])] if extra is not None else [])
def pins(p):return {n:{'sha256':v['sha256'],'size':v['size']} for n,v in p['baseline']['all_prior_asset_pins'].items()}
def chosen(h,extra=None):
    out={}
    for handoff,_ in candidates(h,extra=extra):
        for v in handoff['images'].values():
            require(v['release_asset'] not in out,'duplicate candidate archive')
            out[v['release_asset']]={'sha256':v['image_archive_sha256'],'size':v['image_archive_size']}
    return out
def baselines(p,trust,base_dir=ROOT/'plugins/connectors'):
    require(digest(trust)==TRUST,'wrong public trust root');old=pins(p);out={};order=None;expected=set()
    for a in ARCHES:
        classic=None
        for s in STORES:
            n=prior.catalog_name(a,s);file=base_dir/n
            for path in (file,Path(str(file)+'.sig')):prior.verify_asset(path,old[path.name]);expected.add(path.name)
            b=plugin_catalog.load_verified(file,trust);ids=[x['id'] for x in b['plugins']]
            require(b['release_tag']==OLD and b['version']==OLD_VERSION and b['target_platform']=='linux/'+a and b.get('image_store','classic')==s and len(ids)==len(set(ids))==95 and ID not in ids,'wrong signed base')
            require(order is None or order==ids,'baseline order mismatch');order=ids
            agent='tp-agent-linux-'+a;expected.add(agent);require(old[agent]['sha256']==b['agent_sha256'],'agent pin')
            identities=[]
            for e in b['plugins']:
                plugin_catalog.check_entry(e);asset=plugin_bundle._release_image_name(e['id'],a);expected.add(asset)
                require(e['image_archive_sha256']==old[asset]['sha256'] and ('image_archive_size' not in e or e['image_archive_size']==old[asset]['size']),'prior archive pin')
                identities.append({k:v for k,v in e.items() if k!='image_id'})
            require(classic is None or classic==identities,'classic/containerd base differs beyond image ID');classic=identities;out[a,s]=b
    require(set(old)==expected and len(expected)==200,'prior asset set not exact');return out
def image_inputs(p,h,extra=None):
    old={n:v for n,v in pins(p).items() if n.endswith('.tar') or n.startswith('tp-agent-linux-')};new=chosen(h,extra)
    require(len(old)==192 and len(new)==2*(1+(extra is not None)) and not set(old)&set(new),'append asset overlap');return {**old,**new}
def verify_candidate(h,images,extra=None):
    for handoff,_ in candidates(h,extra=extra):
        for a,im in handoff['images'].items():
            path=images/im['release_asset'];meta=image_metadata(path,a,handoff['id'],repo_tag=im['repo_tag'])
            require(all(meta[k]==im[k] for k in meta),'candidate archive mismatch')
            v104.verify_candidate_archive(handoff,a,path)
            require(shared.app_digest(path)==im['app_sha256'],'candidate executable mismatch')
def verify_inputs(p,h,images,extra=None):
    prior.directory(images);expected=image_inputs(p,h,extra)
    require({x.name for x in images.iterdir()}==set(expected),'require exact reviewed image/Agent files')
    for n,record in expected.items():prior.verify_asset(images/n,record)
    verify_candidate(h,images,extra)
def planned(bases,h,template,revision,published,extra=None):
    require(prior.hex40(revision),'installer revision pin')
    require(type(published)is int and max(x['published_at'] for x in bases.values())<published<=int(time.time())<min(x['expires_at'] for x in bases.values()),'catalog validity window')
    result={}
    for (a,s),old in bases.items():
        c=copy.deepcopy(old)
        for handoff,tmpl in candidates(h,template,extra):
            e=copy.deepcopy(tmpl);im=handoff['images'][a]
            e.update(image_id=im['manifest_id'] if s=='containerd' else im['image_id'],image_platform='linux/'+a,image_archive_sha256=im['image_archive_sha256'],image_archive_size=im['image_archive_size'],source_commit=handoff['source_commit'],installer_commit=revision)
            plugin_catalog.check_entry(e);require(e['id']==handoff['id'] and e['version']=='1.0.0','candidate entry identity')
            if e['id']==ID:require(e['env_user']['POWERWALL_GATEWAY_CA_B64']['required'] and e['env_user']['POWERWALL_GATEWAY_CA_B64']['secret'],'required operator CA contract')
            else:require(e['id']==P011_ID and e['env_user']['RSCP_ALLOWED_CIDRS']['required'] and not e['env_user']['RSCP_ALLOWED_CIDRS']['secret'],'P011 operator CIDR contract')
            c['plugins'].append(e)
        require(c['plugins'][:95]==old['plugins'] and len(c['plugins'])==len({x['id'] for x in c['plugins']})==96+(extra is not None),'append changed prior entries')
        c.update(version=VERSION,release_tag=TAG,published_at=published,expires_at=min(x['expires_at'] for x in bases.values()))
        plugin_catalog.validate_catalog_bundle(c);result[a,s]=c
    return result
def verify_output(out,bases,h,template,revision,trust=None,extra=None):
    prior.directory(out);names={prior.catalog_name(a,s) for a in ARCHES for s in STORES}
    if trust is not None:names|={n+'.sig' for n in list(names)}
    require({x.name for x in out.iterdir()}==names,'wrong catalog/signature output inventory')
    first=out/prior.catalog_name(ARCHES[0],STORES[0]);prior.regular(first);published=shared.strict_json(first)['published_at']
    expected=planned(bases,h,template,revision,published,extra)
    for (a,s),c in expected.items():
        p=out/prior.catalog_name(a,s);prior.regular(p);require(p.read_bytes()==prior.render(c),'catalog bytes differ')
        if trust is not None:require(plugin_catalog.load_verified(p,trust)==c,'signed catalog mismatch')
