"""Read-only single HTTP poll plan: public v108 only, no signing or release writes."""
import argparse,copy,hashlib,json,sys
from pathlib import Path
# Reuse existing reviewed input/packager helpers from exact activated installer checkout.
import replace_modbus_v103_catalog as prior
import plan_control_v106_catalog as v106
from build_connector_catalog import ARCHES,digest,image_metadata,require
import plugin_catalog,plugin_bundle,tp819_v104_catalog as v104

HERE=Path(__file__).resolve().parents[1]
LOCK=HERE/'packaging/http-poll-v109-baseline-lock.json'
BASE_PIN='98ebd4e28c53a6501acbcf3d3786138db7ad57f0ca8c498f9029371389949bb0'
ID='http-poll'
NEW_TAG='plugin-connectors-v1.0.9'
NEW_VERSION='1.6.5'
OLD_SOURCE='3f4a5f419ca369aee60238ba561fdfd55ea7d662'

def base(lock_path=LOCK,bdir=HERE/'baseline',trust=None):
    prior.regular(lock_path);require(digest(lock_path)==BASE_PIN,'wrong exact v108 baseline lock bytes')
    l=v106.strict_json(lock_path);prior.directory(bdir)
    trust=trust or bdir/'stock-public.pem';prior.regular(trust);require(digest(trust)==prior.TRUST==l['stock_public_root_sha256'],'wrong stock public root')
    require(l['previous_release_id']==501094520 and l['previous_tag']=='plugin-connectors-v1.0.8' and l['previous_version']=='1.6.4' and l['release_tag']==NEW_TAG and l['catalog_version']==NEW_VERSION,'wrong v108 -> v109 exact identity')
    require(l['previous_release_target']=='066604bb8abef5b34e3d7d5bad37e54ced133903' and l['base_pages_commit']=='320eb01f9f239e6722ef14caa6acc2613b03b3f1','wrong approved v108 revision')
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
                if e['id']==ID:require(e==l['previous_target_entries'][variant] and e['version']=='1.0.1' and e['source_commit']==OLD_SOURCE,'wrong HTTP poll predecessor')
                identities.append({k:v for k,v in e.items() if k!='image_id'})
            require(common is None or common==identities,'classic/containerd differ beyond image IDs');common=identities
            plugin_catalog.validate_catalog_bundle(c)
    require(len(expected)==200 and set(l['previous_assets'])==expected,'wrong exact v108 inventory')
    require(len({a['asset_id'] for a in l['previous_assets'].values()})==200 and all(type(a['asset_id']) is int and a['asset_id']>0 for a in l['previous_assets'].values()),'wrong asset IDs')
    return l,b

def runtime_contract(old,t):
    require(old['id']==t['id']==ID and old['kind']==t['kind']=='service' and old['version']=='1.0.1' and t['version']=='1.1.1','target scope')
    for k in ('args','delivery','entrypoint','env','env_user','health','identity'):
        require(t[k]==old[k],'production contract changed: '+k)
    require(t['delivery']=='on-demand' and t['entrypoint']=='/app' and t['args']==[] and t['env'][-1]=='SERVICE_SYNC_INTERVAL=10s','runtime defaults changed')
    require(set(t['env_user'])=={'HTTP_POLL_ALLOWED_CIDRS'},'new env forbidden')
    cidr=t['env_user']['HTTP_POLL_ALLOWED_CIDRS']
    require(cidr['required'] is True and cidr['secret'] is False and 'default' not in cidr and '/0 forbidden' in cidr['description'],'operator CIDR contract weakened')
    p,o=t['platform'],old['platform']
    require(set(p)==set(o) and all(p[k]==o[k] for k in ('binding','http_port','network_alias','service_identifier')) and p['binding']=='none','platform identity changed')
    require(p['service_plugin']['service_type']==o['service_plugin']['service_type']==2 and p['service_plugin']['config']==o['service_plugin']['config'],'plugin scope changed')
    require(t['display_name']==p['service_plugin']['name']=='HTTP 主动采集（默认监测） [http-poll]' and t['description']==p['service_plugin']['description'] and 'managed control requires compatible owner backend and validated model' in t['description'],'descriptive scope mismatch')

def plan_catalogs(lock,bases,h,m,revision,now):
    assets=lock["previous_assets"]
    require(prior.hex40(revision) and h["source_commit"]=="00de0512b7ab19ca86ff6e1aec228653853c86d9" and h["id"]==m["plugin_id"]==ID and h["version"]==m["version"]=="1.1.1","exact P001 source required")
    require(set(h["images"])==set(ARCHES),"exact two architectures")
    result={}
    require(set(bases)=={(a,s) for a in ARCHES for s in prior.STORES},'exact four variants')
    targets={v['release_asset'] for v in h['images'].values()}
    require(targets=={plugin_bundle._release_image_name(ID,a) for a in ARCHES},'exact 2 archive replacements')
    retained={n:v for n,v in assets.items() if (n.endswith('.tar') or n.startswith('tp-agent-linux-')) and n not in targets}
    require(len(retained)==190 and sum(n.endswith('.tar') for n in retained)==188 and sum(n.startswith('tp-agent-linux-') for n in retained)==2,'retained archive/Agent count')
    for (arch,store),old in bases.items():
        require(old['release_tag']=='plugin-connectors-v1.0.8' and old['version']=='1.6.4' and old['published_at']<now<old['expires_at'],'publication window or predecessor invalid')
        c=copy.deepcopy(old)
        e=next(x for x in c['plugins'] if x['id']==ID);t=h['template'];runtime_contract(e,t)
        img=h['images'][arch];image=img['image_id' if store=='classic' else 'manifest_id']
        require(prior.image_id(image) and img['image_id']!=img['manifest_id'] and image!=e['image_id'] and prior.hex64(img['image_archive_sha256']) and img['image_archive_sha256']!=e['image_archive_sha256'] and type(img['image_archive_size']) is int and 0<img['image_archive_size']<=512<<20,'candidate archive pin changed/invalid')
        e.update(version=h['version'],source_commit=h['source_commit'],installer_commit=revision,image_id=image,image_archive_sha256=img['image_archive_sha256'],image_archive_size=img['image_archive_size'],display_name=t['display_name'],description=t['description'])
        e['platform']['service_plugin']['name']=t['platform']['service_plugin']['name'];e['platform']['service_plugin']['description']=t['platform']['service_plugin']['description']
        plugin_catalog.check_entry(e)
        c.update(release_tag=NEW_TAG,version=NEW_VERSION,published_at=now)
        require([x for x in c['plugins'] if x['id']!=ID]==[x for x in old['plugins'] if x['id']!=ID] and len(c['plugins'])==95 and [x['id'] for x in c['plugins']]==[x['id'] for x in old['plugins']],'unrelated plugin entries changed')
        require({k:v for k,v in c.items() if k not in ('plugins','release_tag','version','published_at')}=={k:v for k,v in old.items() if k not in ('plugins','release_tag','version','published_at')},'unrelated envelope changed')
        plugin_catalog.validate_catalog_bundle(c)
        result[(arch,store)]=c
    for arch in ARCHES:
        a,b=[next(x for x in result[(arch,s)]['plugins'] if x['id']==ID) for s in prior.STORES]
        require({k:v for k,v in a.items() if k!='image_id'}=={k:v for k,v in b.items() if k!='image_id'},'target variants differ beyond store ID')
    return result


def verify_inventory(lock,h,images):
    prior.directory(images);expected={n:p for n,p in lock['previous_assets'].items() if n.endswith('.tar') or n.startswith('tp-agent-linux-')}
    targets={v['release_asset']:{'sha256':v['image_archive_sha256'],'size':v['image_archive_size']} for v in h['images'].values()}
    require(set(targets)=={plugin_bundle._release_image_name(ID,a) for a in ARCHES} and set(targets)<=set(expected) and len(expected)==192 and set(expected)=={p.name for p in images.iterdir()},'exact 192 image/Agent inputs required')
    for n,pin in expected.items():prior.verify_asset(images/n,targets.get(n,pin))
    return {'replaced_archives':2,'retained_archives':188,'retained_agents':2}
