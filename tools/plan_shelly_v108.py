"""Read-only single Shelly plan: public v107 only, no signing or release writes."""
import argparse,copy,hashlib,json,sys
from pathlib import Path
# Reuse existing reviewed input/packager helpers from exact activated installer checkout.
import replace_modbus_v103_catalog as prior
import plan_control_v106_catalog as v106
from build_connector_catalog import ARCHES,digest,image_metadata,require
import plugin_catalog,plugin_bundle,tp819_v104_catalog as v104

HERE=Path(__file__).resolve().parents[1]
LOCK=HERE/'packaging/shelly-v108-baseline-lock.json'
BASE_PIN='5ef1dc0f575d54ce20a574d9ab474bd8614d3fb1e7aa41ac18fc850d070da341'
ID='shelly-local'
NEW_TAG='plugin-connectors-v1.0.8'
NEW_VERSION='1.6.4'
OLD_SOURCE='e432e3ca3fcc82547d938beb4a2f29407cd19074'

def base(lock_path=LOCK,bdir=HERE/'baseline',trust=None):
    prior.regular(lock_path);require(digest(lock_path)==BASE_PIN,'wrong exact v107 baseline lock bytes')
    l=v106.strict_json(lock_path);prior.directory(bdir)
    trust=trust or bdir/'stock-public.pem';prior.regular(trust);require(digest(trust)==prior.TRUST==l['stock_public_root_sha256'],'wrong stock public root')
    require(l['previous_release_id']==500927283 and l['previous_tag']=='plugin-connectors-v1.0.7' and l['previous_version']=='1.6.3' and l['release_tag']==NEW_TAG and l['catalog_version']==NEW_VERSION,'wrong v107 -> v108 exact identity')
    require(l['previous_release_target']=='24e65a874bae0c4d5d09ac5ad3e64d78d472ea24' and l['base_pages_commit']=='4b06cd6226a3c4da2cf0694afd63f33c96af5d97','wrong approved v107 revision')
    b={};expected=set();order=None;validity=None
    for arch in ARCHES:
        common=None
        for store in prior.STORES:
            n=prior.catalog_name(arch,store);f=bdir/n
            prior.verify_asset(f,l['previous_assets'][n]);prior.verify_asset(Path(str(f)+'.sig'),l['previous_assets'][n+'.sig'])
            c=plugin_catalog.load_verified(f,trust);b[(arch,store)]=c
            require(c['release_tag']==l['previous_tag'] and c['version']==l['previous_version'] and c['target_platform']=='linux/'+arch and c.get('image_store','classic')==store,'wrong baseline identity')
            variant=f'linux/{arch}/{store}';ref=l['baselines'][variant]
            require(ref['catalog_sha256']==l['previous_assets'][n]['sha256'] and ref['signature_sha256']==l['previous_assets'][n+'.sig']['sha256'] and ref['agent_sha256']==c['agent_sha256'],'wrong baseline pins')
            require(order is None or order==[x['id'] for x in c['plugins']],'entry order changed')
            order=[x['id'] for x in c['plugins']];require(len(order)==len(set(order))==95 and order.count(ID)==1,'wrong entries')
            window=(c['published_at'],c['expires_at']);require(validity is None or validity==window,'window mismatch');validity=window
            agent='tp-agent-linux-'+arch;require(l['previous_assets'][agent]['sha256']==c['agent_sha256'],'agent pin mismatch')
            expected.update((n,n+'.sig',agent))
            identities=[]
            for e in c['plugins']:
                plugin_catalog.check_entry(e)
                an=plugin_bundle._release_image_name(e['id'],arch);expected.add(an);pin=l['previous_assets'][an]
                require(prior.image_id(e['image_id']) and e['image_archive_sha256']==pin['sha256'] and e.get('image_archive_size',pin['size'])==pin['size'],'image pin mismatch')
                if e['id']==ID:require(e==l['previous_target_entries'][variant] and e['version']=='1.0.2' and e['source_commit']==OLD_SOURCE,'wrong Shelly predecessor')
                identities.append({k:v for k,v in e.items() if k!='image_id'})
            require(common is None or common==identities,'classic/containerd differ beyond image IDs');common=identities
            plugin_catalog.validate_catalog_bundle(c)
    require(len(expected)==200 and set(l['previous_assets'])==expected,'wrong exact v107 inventory')
    require(len({a['asset_id'] for a in l['previous_assets'].values()})==200 and all(type(a['asset_id']) is int and a['asset_id']>0 for a in l['previous_assets'].values()),'wrong asset IDs')
    return l,b

def runtime_contract(old,t):
    # Final candidate may use source derived template but production security contract must be exact.
    require(t['id']==ID and t['version']=='1.0.3' and t['kind']==old['kind']=='service','wrong candidate identity')
    require(t.get('delivery')==old.get('delivery')=='on-demand','wrong delivery')
    require(t['entrypoint']==old['entrypoint']=='/app' and t['args']==old['args']==[] and t['health']==old['health'] and t['identity']==old['identity'],'runtime shape changed')
    require(t['env']==old['env'] and t['env_user']==old['env_user'],'candidate must preserve exact production CIDR and 10s, no fixed fixture CIDR or new env')
    require(old['env'][-1]=='SERVICE_SYNC_INTERVAL=10s' and set(old['env_user'])=={'SHELLY_ALLOWED_CIDRS'} and old['env_user']['SHELLY_ALLOWED_CIDRS']['required'] is True and not old['env_user']['SHELLY_ALLOWED_CIDRS'].get('default'),'baseline operator contract invalid')
    p=t['platform'];o=old['platform']
    require(set(p)==set(o) and all(p[k]==o[k] for k in ('binding','service_identifier','http_port','network_alias')) and p['service_plugin']['config']==o['service_plugin']['config'] and p['service_plugin']['service_type']==o['service_plugin']['service_type'],'platform control scope changed')

def plan_catalogs(lock,bases,h,m,revision,now):
    # Internal pure transform after independent reviewed candidate verification.
    require(prior.hex40(revision) and prior.hex40(h['source_commit']) and h['source_commit']!=OLD_SOURCE and h['id']==m['plugin_id']==ID and h['version']==m['version']=='1.0.3' and set(h['images'])==set(ARCHES),'candidate pins missing')
    result={}
    for (arch,store),old in bases.items():
        require(old['published_at']<now<old['expires_at'],'baseline expired')
        c=copy.deepcopy(old);e=next(x for x in c['plugins'] if x['id']==ID)
        runtime_contract(e,h['template']);img=h['images'][arch];target_id=img['image_id' if store=='classic' else 'manifest_id']
        require(img['release_asset']==plugin_bundle._release_image_name(ID,arch) and prior.image_id(img['image_id']) and prior.image_id(img['manifest_id']) and img['image_id']!=img['manifest_id'] and prior.hex64(img['image_archive_sha256']) and type(img['image_archive_size']) is int and 0<img['image_archive_size']<=512<<20 and img['image_archive_sha256']!=e['image_archive_sha256'] and target_id!=e['image_id'],'invalid or unchanged candidate')
        e.update(version='1.0.3',source_commit=h['source_commit'],installer_commit=revision,image_id=target_id,image_archive_sha256=img['image_archive_sha256'],image_archive_size=img['image_archive_size'],display_name=m['name']+' ['+ID+']',description=m['summary'])
        e['platform']['service_plugin']['name']=e['display_name'];e['platform']['service_plugin']['description']=e['description']
        plugin_catalog.check_entry(e)
        c.update(release_tag=NEW_TAG,version=NEW_VERSION,published_at=now)
        require([x for x in old['plugins'] if x['id']!=ID]==[x for x in c['plugins'] if x['id']!=ID] and len([x for x in c['plugins'] if x['id']!=ID])==94 and [x['id'] for x in c['plugins']]==[x['id'] for x in old['plugins']],'unrelated entries changed')
        require({k:v for k,v in c.items() if k not in ('plugins','release_tag','version','published_at')}=={k:v for k,v in old.items() if k not in ('plugins','release_tag','version','published_at')},'unrelated metadata changed')
        plugin_catalog.validate_catalog_bundle(c);result[(arch,store)]=c
    return result

def verify_handoff(directory,handoff_sha,manifest_sha,source_repo,bases):
    prior.directory(directory);require(prior.hex64(handoff_sha) and prior.hex64(manifest_sha),'exact independent candidate pins missing')
    hp=directory/'candidate-archive-handoff.json';prior.regular(hp);require(digest(hp)==handoff_sha,'handoff hash mismatch');h=v106.strict_json(hp)
    require(h['schema']=='tp819-candidate-archive-handoff-v1' and h['task']=='P045' and h['id']==ID and h['repository']=='ThingsPanel/thingspanel-connector-shelly-local' and h['version']=='1.0.3' and h['stock_validator_commit']=='a2c8b50b8caea78b704056494ee2a0445151c03b' and v106.proof_record(h['build_evidence']) and v106.proof_record(h['stock_acceptance_evidence']),'wrong candidate identity/proofs')
    v106.verify_source(source_repo,h)
    runtime_contract(next(x for x in bases[('amd64','classic')]['plugins'] if x['id']==ID),h['template'])
    mp=directory/'manifest.ready-for-root-review.json';require(h['market_manifest_draft']==mp.name and digest(mp)==manifest_sha,'manifest hash mismatch');m=v106.strict_json(mp)
    require(m['plugin_id']==ID and m['version']==h['version'] and m['license']=='Apache-2.0' and m['repository_url']=='https://github.com/'+h['repository'] and m['documentation_url']==m['repository_url']+'/blob/'+h['source_commit']+'/README.md' and m['image']==h['public_index'] and set(m['architectures'])==set(ARCHES) and prior.image_id(h['public_index'].rsplit('@',1)[1]) and h['public_index'].startswith('ghcr.io/thingspanel/thingspanel-connector-shelly-local@'),'wrong manifest identity')
    require(set(h['images'])==set(ARCHES),'both architectures required')
    for arch,img in h['images'].items():
        filename=plugin_bundle._release_image_name(ID,arch);tag='ghcr.io/thingspanel/thingspanel-connector-shelly-local:compatibility-test-'+arch
        require(img['release_asset']==filename and img['repo_tag']==tag and prior.hex64(img['app_sha256']),'wrong archive tag')
        path=directory/filename;meta=image_metadata(path,arch,ID,repo_tag=tag)
        require(all(meta[k]==img[k] for k in meta),'archive metadata mismatch')
        v104.verify_candidate_archive(h,arch,path);require(v106.app_digest(path)==img['app_sha256'],'app mismatch')
    return h,m

def verify_inventory(lock,h,images):
    prior.directory(images);expected={n:p for n,p in lock['previous_assets'].items() if n.endswith('.tar') or n.startswith('tp-agent-linux-')}
    targets={v['release_asset']:{'sha256':v['image_archive_sha256'],'size':v['image_archive_size']} for v in h['images'].values()}
    require(set(targets)=={plugin_bundle._release_image_name(ID,a) for a in ARCHES} and set(targets)<=set(expected) and len(expected)==192 and set(expected)=={p.name for p in images.iterdir()},'exact 192 image/Agent inputs required')
    for n,pin in expected.items():prior.verify_asset(images/n,targets.get(n,pin))
    return {'replaced_archives':2,'retained_archives':188,'retained_agents':2}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--candidate',type=Path);p.add_argument('--source-repo',type=Path);p.add_argument('--handoff-sha256');p.add_argument('--manifest-sha256');a=p.parse_args()
    l,b=base();r={'status':'verified public v107 baseline only; HOLD candidate, root review, draft signing','previous_release_id':l['previous_release_id'],'entries':95,'assets':200,'scope':ID,'retained_entries':94,'retained_archives':188,'retained_agents':2,'draft_tag':NEW_TAG,'catalog_version':NEW_VERSION}
    if a.candidate:
        h,m=verify_handoff(a.candidate,a.handoff_sha256,a.manifest_sha256,a.source_repo,b)
        r.update(status='verified local candidate bytes only; HOLD independent production packaged acceptance/root review/draft authorization',source_commit=h['source_commit'])
    print(json.dumps(r,indent=2))
if __name__=='__main__':main()
