"""Read-only exact P019+P045 two-target plan: public v109 only, no signing or release writes."""
import argparse,copy,hashlib,json,sys
from pathlib import Path
# Reuse existing reviewed input/packager helpers from exact activated installer checkout.
import replace_modbus_v103_catalog as prior
import plan_control_v106_catalog as v106
from build_connector_catalog import ARCHES,digest,image_metadata,require
import plugin_catalog,plugin_bundle,tp819_v104_catalog as v104

HERE=Path(__file__).resolve().parents[1]
LOCK=HERE/'packaging/v110-batch-baseline-lock.json'
BASE_PIN='5a4e22ef40c32d4cb521faae6e04c2267a9ea49f76ee67b1cfd16d58cdd5175d'
SCOPE={'homematic-local','shelly-local'}
TASKS={'homematic-local':'P019','shelly-local':'P045'}
CIDRS={'homematic-local':'HOMEMATIC_ALLOWED_CIDRS','shelly-local':'SHELLY_ALLOWED_CIDRS'}
NEW_VERSIONS={'homematic-local':'1.0.2','shelly-local':'1.0.4'}
NEW_SOURCES={'homematic-local':'a1ab86ebeb09bb52fa2e065ebaf937877c458489','shelly-local':'518cc0735cc83e3d53ea6cb7e1e85fcd55f2176a'}
NEW_INDEXES={'homematic-local':'ghcr.io/thingspanel/thingspanel-connector-homematic-local@sha256:bb76a8e0b90f566832c57bf357c4e62d208333c63c682bdf481888021ad66137','shelly-local':'ghcr.io/thingspanel/thingspanel-connector-shelly-local@sha256:c183a7bce6885a3298250aac09ad3d2a15a944e2fbe9d2fb68cf15d59d17e215'}
OLD_VERSIONS={'homematic-local':'1.0.1','shelly-local':'1.0.3'}
OLD_SOURCES={'homematic-local':'e9a91ae41b957952f7e48fd8ad4ef19ae612ac66','shelly-local':'858da57e8dc9aefa92fc173d4ff7c86c75c25dde'}
NEW_TAG='plugin-connectors-v1.0.10'
NEW_VERSION='1.6.6'

def base(lock_path=LOCK,bdir=HERE/'baseline',trust=None):
    prior.regular(lock_path);require(digest(lock_path)==BASE_PIN,'wrong exact v109 baseline lock bytes')
    l=v106.strict_json(lock_path);prior.directory(bdir)
    trust=trust or bdir/'stock-public.pem';prior.regular(trust);require(digest(trust)==prior.TRUST==l['stock_public_root_sha256'],'wrong stock public root')
    require(l['previous_release_id']==501173590 and l['previous_tag']=='plugin-connectors-v1.0.9' and l['previous_version']=='1.6.5' and l['release_tag']==NEW_TAG and l['catalog_version']==NEW_VERSION,'wrong v109 -> v110 exact identity')
    require(l['previous_release_target']=='3df297cb7c9cbcc77f7117cd515453b4db290000' and l['base_pages_commit']=='48861ed3463537085d887c3649d7c6bf249651bf','wrong approved v109 revision')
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
            order=[x['id'] for x in c['plugins']];require(len(order)==len(set(order))==95 and all(order.count(name)==1 for name in SCOPE),'wrong entries')
            window=(c['published_at'],c['expires_at']);require(validity is None or validity==window,'window mismatch');validity=window
            agent='tp-agent-linux-'+arch;require(l['previous_assets'][agent]['sha256']==c['agent_sha256'],'agent pin mismatch')
            expected.update((n,n+'.sig',agent))
            identities=[]
            for e in c['plugins']:
                plugin_catalog.check_entry(e)
                an=plugin_bundle._release_image_name(e['id'],arch);expected.add(an);pin=l['previous_assets'][an]
                require(prior.image_id(e['image_id']) and e['image_archive_sha256']==pin['sha256'] and e.get('image_archive_size',pin['size'])==pin['size'],'image pin mismatch')
                if e['id'] in SCOPE:require(e==l['previous_target_entries'][variant][e['id']] and e['version']==OLD_VERSIONS[e['id']] and e['source_commit']==OLD_SOURCES[e['id']],'wrong target predecessor')
                identities.append({k:v for k,v in e.items() if k!='image_id'})
            require(common is None or common==identities,'classic/containerd differ beyond image IDs');common=identities
            plugin_catalog.validate_catalog_bundle(c)
    require(len(expected)==200 and set(l['previous_assets'])==expected,'wrong exact v109 inventory')
    require(len({a['asset_id'] for a in l['previous_assets'].values()})==200 and all(type(a['asset_id']) is int and a['asset_id']>0 for a in l['previous_assets'].values()),'wrong asset IDs')
    return l,b

def runtime_contract(name,old,t):
    require(name in SCOPE and old['id']==t['id']==name and old['kind']==t['kind']=='service' and old['version']==OLD_VERSIONS[name] and t['version']!=old['version'],'target scope')
    for k in ('args','delivery','entrypoint','env','env_user','health','identity'):
        require(t[k]==old[k],'production contract changed: '+name+'/'+k)
    require(t['delivery']=='on-demand' and t['entrypoint']=='/app' and t['args']==[] and t['env'][-1]=='SERVICE_SYNC_INTERVAL=10s','runtime defaults changed')
    require(set(t['env_user'])=={CIDRS[name]},'new env forbidden')
    cidr=t['env_user'][CIDRS[name]]
    require(cidr['required'] is True and cidr['secret'] is False and 'default' not in cidr and '/0 forbidden' in cidr['description'],'operator CIDR contract weakened')
    p,o=t['platform'],old['platform']
    require(set(p)==set(o) and all(p[k]==o[k] for k in ('binding','http_port','network_alias','service_identifier')) and p['binding']=='none','platform identity changed')
    require(p['service_plugin']['service_type']==o['service_plugin']['service_type']==2 and p['service_plugin']['config']==o['service_plugin']['config'],'plugin scope changed')


def target_pins(reviewed):
    require(set(reviewed)==SCOPE,'exact two independently reviewed candidates required')
    targets={}
    for name,row in reviewed.items():
        h=row['handoff'];pre=row['prelock'];m=row['manifest']
        require(h['schema']=='tp819-candidate-archive-handoff-v1' and h['task']==TASKS[name] and h['id']==m['plugin_id']==name and h['repository']=='ThingsPanel/thingspanel-connector-'+name and h['version']==m['version']==pre['version']==NEW_VERSIONS[name] and h['source_commit']==pre['source_commit']==NEW_SOURCES[name] and h['public_index']==m['image']==pre['public_index']==NEW_INDEXES[name] and m['license']=='Apache-2.0','target identity or release policy drift')
        require(prior.hex40(h['source_commit']) and h['source_commit']!=OLD_SOURCES[name] and pre['source_merge']['sha']!=h['source_commit'] and prior.hex40(pre['source_merge']['sha']) and pre['source_merge']['parents'][-1]==h['source_commit'] and prior.hex40(pre['source_merge']['tree']),'target source merge absent')
        require(set(h['images'])==set(ARCHES) and h['images']==pre['archives'],'both immutable original architectures required')
        source_template=copy.deepcopy(h['source_template'])
        if name=='shelly-local':
            require('delivery' not in source_template and 'network_alias' not in source_template['platform'],'unexpected P045 source derivation')
            source_template['delivery']='on-demand'
            source_template['platform']['network_alias']='shelly-local' # exact two-field reviewed derivation
        require(h['template']==source_template and h['source_template_sha256']==pre['source_template_sha256'] and h['template_sha256']==pre['template_sha256'],'source template drift')
        require(hashlib.sha256(v106.jbytes(h['template'])).hexdigest()==h['template_sha256'],'canonical source template drift')
        require(set(pre['catalog_display_only'])=={'display_name','description'} and all(isinstance(x,str) and bool(x.strip()) for x in pre['catalog_display_only'].values()) and '未进行真机验收' in pre['catalog_display_only']['description'],'display-only evidence missing')
        for arch,img in h['images'].items():
            filename=plugin_bundle._release_image_name(name,arch)
            require(img['release_asset']==filename and filename not in targets and prior.image_id(img['image_id']) and prior.image_id(img['manifest_id']) and img['image_id']!=img['manifest_id'] and prior.hex64(img['image_archive_sha256']) and type(img['image_archive_size']) is int and 0<img['image_archive_size']<=512<<20,'invalid exact immutable candidate archives')
            targets[filename]={'sha256':img['image_archive_sha256'],'size':img['image_archive_size']}
    require(len(targets)==4,'four exact candidate archives required')
    return targets


def plan_catalogs(lock,bases,reviewed,revision,now):
    require(prior.hex40(revision) and type(now) is int,'exact installer revision and publication time')
    require(set(bases)=={(a,s) for a in ARCHES for s in prior.STORES},'exact four variants')
    targets=target_pins(reviewed)
    retained={n for n in lock['previous_assets'] if (n.endswith('.tar') or n.startswith('tp-agent-linux-')) and n not in targets}
    require(len(retained)==188 and sum(n.endswith('.tar') for n in retained)==186 and sum(n.startswith('tp-agent-linux-') for n in retained)==2,'wrong retained archive/Agent count')
    result={}
    for (arch,store),old in bases.items():
        require(old['release_tag']=='plugin-connectors-v1.0.9' and old['version']=='1.6.5' and old['published_at']<now<old['expires_at'],'publication window or predecessor invalid')
        c=copy.deepcopy(old)
        for e in c['plugins']:
            name=e['id']
            if name not in SCOPE:continue
            row=reviewed[name];h=row['handoff'];t=h['template'];runtime_contract(name,e,t)
            img=h['images'][arch];image=img['image_id' if store=='classic' else 'manifest_id']
            require(image!=e['image_id'] and img['image_archive_sha256']!=e['image_archive_sha256'],'candidate archive must replace predecessor')
            display=row['prelock']['catalog_display_only']
            e.update(version=h['version'],source_commit=h['source_commit'],installer_commit=revision,image_id=image,image_archive_sha256=img['image_archive_sha256'],image_archive_size=img['image_archive_size'],display_name=display['display_name'],description=display['description'])
            e['platform']['service_plugin']['name']=display['display_name'];e['platform']['service_plugin']['description']=display['description']
            plugin_catalog.check_entry(e)
        c.update(release_tag=NEW_TAG,version=NEW_VERSION,published_at=now)
        require([x for x in c['plugins'] if x['id'] not in SCOPE]==[x for x in old['plugins'] if x['id'] not in SCOPE] and len([x for x in c['plugins'] if x['id'] not in SCOPE])==93 and [x['id'] for x in c['plugins']]==[x['id'] for x in old['plugins']],'unrelated plugin entries or order changed')
        require({k:v for k,v in c.items() if k not in ('plugins','release_tag','version','published_at')}=={k:v for k,v in old.items() if k not in ('plugins','release_tag','version','published_at')},'unrelated envelope changed')
        plugin_catalog.validate_catalog_bundle(c);result[(arch,store)]=c
    for arch in ARCHES:
        c,d=[result[(arch,s)] for s in prior.STORES]
        require([{k:v for k,v in x.items() if k!='image_id'} for x in c['plugins']]==[{k:v for k,v in x.items() if k!='image_id'} for x in d['plugins']],'store variants differ beyond image IDs')
    return result


def verify_inventory(lock,reviewed,images):
    prior.directory(images)
    expected={n:p for n,p in lock['previous_assets'].items() if n.endswith('.tar') or n.startswith('tp-agent-linux-')}
    targets=target_pins(reviewed)
    require(set(targets)<=set(expected) and len(expected)==192 and set(expected)=={p.name for p in images.iterdir()},'exact 192 image/Agent inputs required')
    require(sum(n.endswith('.tar') and n not in targets for n in expected)==186 and sum(n.startswith('tp-agent-linux-') for n in expected)==2,'wrong retained inventory')
    for n,pin in expected.items():prior.verify_asset(images/n,targets.get(n,pin))
    return {'replaced_archives':4,'retained_archives':186,'retained_agents':2}
