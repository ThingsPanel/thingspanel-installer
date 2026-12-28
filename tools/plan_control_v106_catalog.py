"""Offline review plan for exactly P017/P045/P051 against public v1.0.4.

Never builds, downloads, signs, stages, uploads, tags, dispatches or changes
Pages. Produces a review summary only; no catalog files can be emitted by CLI.
The held Modbus v1.0.5 draft is never the base. Future draft preparation must
separately verify the 184 retained archives + 2 Agents and all six candidates.
"""
import argparse
import copy
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile

import replace_modbus_v103_catalog as prior
import tp819_v104_catalog as v104
from build_connector_catalog import ARCHES, digest, image_metadata, require
import plugin_bundle
import plugin_catalog

ROOT = Path(__file__).resolve().parents[1]
BASE_INVENTORY = ROOT / 'packaging/modbus-v103-replacement-lock.json'
# Only the immutable previous RELEASE inventory subset is read from the prior
# tool's lock. Pin that subset independently; ignore all held-draft candidates.
BASE_KEYS = ('previous_assets','baselines','previous_release_id','previous_release_target',
             'previous_tag','previous_version','stock_public_root_sha256')
BASE_PIN = 'b552a5db27e50ddd0dc6b006e769da6a28882eb223036cfa470ebab09eb9c855'
PROPOSED_TAG = 'plugin-connectors-v1.0.6'
PROPOSED_VERSION = '1.6.2'
SCOPE = {
    'fritz-aha-local': ('P017','6d63b3f7ede07d66555bbdc75d0b89ab00c5440f','FRITZ','FRITZ_CONTROL_ASSETS'),
    'shelly-local': ('P045','e6aac8b4d46e82d8143cecf37a305630733cabab','SHELLY',None),
    'sonoff-local': ('P051','4b881515c2c779060d3d788ef17e9f68e2c3ce3d','SONOFF','SONOFF_CONTROL_ASSETS'),
}


def jbytes(value):
    return json.dumps(value,sort_keys=True,separators=(',',':')).encode()


def strict_json(path):
    prior.regular(path)
    def pairs(items):
        result={}
        for k,v in items:
            require(k not in result, 'duplicate JSON key')
            result[k]=v
        return result
    return json.loads(path.read_bytes(),object_pairs_hook=pairs)


def base_inventory():
    old=strict_json(BASE_INVENTORY)
    base={k:old[k] for k in BASE_KEYS}
    require(hashlib.sha256(jbytes(base)).hexdigest()==BASE_PIN,'public v104 asset inventory changed')
    return base


def base_plan(trust):
    lock=base_inventory()
    catalogs=prior.load_baselines(lock,trust)
    for (arch,store),catalog in catalogs.items():
        for name,(_,source,_,_) in SCOPE.items():
            entry=next(x for x in catalog['plugins'] if x['id']==name)
            require(entry['version']=='1.0.1' and entry['source_commit']==source,
                    'unexpected public predecessor: '+name)
    return lock,catalogs


def proof_record(value):
    return isinstance(value,dict) and type(value.get('run')) is int and value['run']>0 and \
        type(value.get('attempt')) is int and value['attempt']>0 and \
        any(prior.hex64(v) for k,v in value.items() if k.endswith('sha256'))


def runtime_merge(name,old,template):
    """Never copy example fixture env or relax any production control guard."""
    _,_,prefix,extra=SCOPE[name]
    require(template['id']==name and template['version']=='1.0.2' and template['kind']=='service' and
            template['entrypoint']==old['entrypoint']=='/app' and template['args']==old['args']==[] and
            template['health']==old['health'] and template['identity']==old['identity'],
            'changed runtime identity/health/entrypoint: '+name)
    fixed=old['env']; expected_fixed=fixed[:-1]
    require(fixed[-1]=='SERVICE_SYNC_INTERVAL=10s','unexpected predecessor reconcile interval')
    # FRITZ handoff supplies a separately reviewed derived production template;
    # reject copying the original source-example fixture CIDR.
    require(template['env']==(fixed if name=='fritz-aha-local' else expected_fixed),
            'unexpected candidate fixed env: '+name)
    platform=template['platform']; old_platform=old['platform']
    require(set(platform)==({'binding','service_identifier','http_port','service_plugin'}) or
            set(platform)==({'binding','service_identifier','http_port','service_plugin','network_alias'}),
            'unexpected platform keys: '+name)
    require(all(platform[k]==old_platform[k] for k in ('binding','service_identifier','http_port')) and
            platform.get('network_alias',name)==old_platform['network_alias'] and
            platform['service_plugin']['service_type']==old_platform['service_plugin']['service_type'] and
            platform['service_plugin']['config']==old_platform['service_plugin']['config'],
            'changed runtime platform scope: '+name)
    env=copy.deepcopy(old['env_user']); original=prefix+'_ALLOWED_CIDRS'
    incoming=template['env_user']
    require(set(env)=={original} and env[original]['required'] is True and env[original]['secret'] is False,
            'old required destination policy changed: '+name)
    require(incoming.get(original)==env[original], 'candidate weakened destination policy: '+name)
    if extra:
        item=incoming.get(extra)
        require(isinstance(item,dict) and set(item)=={'required','secret','description','default'} and
                item['required'] is False and item['secret'] is False and item['default']=='{}' and
                isinstance(item['description'],str) and bool(item['description'].strip()),
                'new control allowlist is not optional default-deny: '+name)
        env[extra]=copy.deepcopy(item)
    require(set(incoming)<={original,*([extra] if extra else [])},'unexpected user env addition: '+name)
    return env


def verify_source(repo_path,handoff):
    """Read exact local git blobs, never checkout or execute candidate code."""
    commit=handoff['source_commit']
    def blob(path):
        return subprocess.check_output(['git','-C',str(repo_path),'show',commit+':'+path],timeout=20)
    raw=blob('plugin-catalog-entry.example.json')
    source_template=handoff.get('source_template',handoff['template'])
    source_sha=handoff.get('source_template_sha256',handoff['template_sha256'])
    require(hashlib.sha256(raw).hexdigest()==source_sha and json.loads(raw)==source_template,
            'source template mismatch: '+handoff['id'])
    licenses=handoff['source_license_sha256']
    require({'LICENSE','NOTICE','LICENSE_SCOPE.md'}<=set(licenses),'source licenses missing')
    for path,sha in licenses.items():
        require(path in ('LICENSE','NOTICE','LICENSE_SCOPE.md') or path.startswith('licenses/'), 'unsafe license path')
        require('..' not in Path(path).parts and prior.hex64(sha) and hashlib.sha256(blob(path)).hexdigest()==sha,
                'source license mismatch: '+path)
    require(b'Apache License' in blob('LICENSE') and b'Version 2.0' in blob('LICENSE'),'source license not approved')


def app_digest(path):
    observed=[]
    with tarfile.open(path) as archive:
        man=json.load(archive.extractfile('manifest.json'))[0]
        config=json.load(archive.extractfile(man['Config']))['config']
        require(config.get('Env')==['PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'],
                'unexpected image-level environment or test trust path')
        for name in man['Layers']:
            with tarfile.open(fileobj=io.BytesIO(archive.extractfile(name).read()),mode='r:*') as layer:
                for member in layer:
                    n=member.name.removeprefix('./').lstrip('/')
                    if n=='.wh.app':raise ValueError('app whiteout')
                    if n=='app':
                        require(member.isfile() and bool(member.mode & 0o111), 'unsafe app executable')
                        observed.append(hashlib.file_digest(layer.extractfile(member),'sha256').hexdigest())
    require(len(observed)==1,'missing or ambiguous app executable')
    return observed[0]


def verify_handoff(name,directory,handoff_sha,manifest_sha,source_repo,bases):
    """Verify exact reviewed bytes only; receipt hashes don't prove remote runs."""
    require(name in SCOPE and prior.hex64(handoff_sha) and prior.hex64(manifest_sha),'missing reviewed exact pins')
    task,_,_,_=SCOPE[name]
    prior.directory(directory)
    hpath=directory/'candidate-archive-handoff.json';prior.regular(hpath)
    require(digest(hpath)==handoff_sha,'handoff hash mismatch: '+name)
    h=strict_json(hpath)
    repo='ThingsPanel/thingspanel-connector-'+name
    index_prefix='ghcr.io/thingspanel/thingspanel-connector-'+name+'@'
    require(h['schema']=='tp819-candidate-archive-handoff-v1' and h['task']==task and h['id']==name and
            h['repository']==repo and h['version']=='1.0.2' and prior.hex40(h['source_commit']) and
            h['public_index'].startswith(index_prefix) and prior.image_id(h['public_index'][len(index_prefix):]) and
            h['market_manifest_draft']=='manifest.ready-for-root-review.json' and
            h['stock_validator_commit']=='a2c8b50b8caea78b704056494ee2a0445151c03b' and
            proof_record(h['build_evidence']) and proof_record(h['stock_acceptance_evidence']),
            'candidate identity/evidence missing: '+name)
    verify_source(source_repo,h)
    if name=='fritz-aha-local':
        require('source_template' in h and prior.hex64(h['source_template_sha256']),'FRITZ original source template evidence missing')
        template_path=directory/'catalog-template.review-only.json';prior.regular(template_path)
        require(digest(template_path)==h['template_sha256'] and strict_json(template_path)==h['template'],
                'FRITZ production-derived template mismatch')
    mpath=directory/h['market_manifest_draft'];prior.regular(mpath);require(digest(mpath)==manifest_sha,'reviewed market manifest hash mismatch')
    m=strict_json(mpath)
    require(m['plugin_id']==name and m['version']==h['version'] and m['repository_url']=='https://github.com/'+repo and
            m['documentation_url']==m['repository_url']+'/blob/'+h['source_commit']+'/README.md' and
            m['image']==h['public_index'] and m['license']=='Apache-2.0' and set(m['architectures'])==set(ARCHES) and
            all(isinstance(m[k],str) and bool(m[k].strip()) for k in ('name','summary')),
            'candidate market identity mismatch: '+name)
    require(set(h['images'])==set(ARCHES),'both exact architecture archives required')
    runtime_merge(name,next(x for x in bases[('amd64','classic')]['plugins'] if x['id']==name),h['template'])
    for arch,img in h['images'].items():
        filename=plugin_bundle._release_image_name(name,arch)
        tag=index_prefix.removesuffix('@')+':compatibility-test-'+arch
        require(img['release_asset']==filename and img['repo_tag']==tag and prior.hex64(img['app_sha256']), 'candidate image name/tag mismatch')
        archive=directory/filename; prior.regular(archive)
        meta=image_metadata(archive,arch,name,repo_tag=tag)
        require(all(meta[k]==img[k] for k in meta),'archive differs from reviewed metadata: '+filename)
        require(meta['image_id']!=meta['manifest_id'],'classic/containerd ID must differ')
        v104.verify_candidate_archive(h,arch,archive)
        require(app_digest(archive)==img['app_sha256'],'app bytes mismatch: '+filename)
        old=next(x for x in bases[(arch,'classic')]['plugins'] if x['id']==name)
        old_oci=next(x for x in bases[(arch,'containerd')]['plugins'] if x['id']==name)
        require(meta['image_archive_sha256']!=old['image_archive_sha256'] and meta['image_id']!=old['image_id'] and
                meta['manifest_id']!=old_oci['image_id'],'candidate archive did not replace predecessor: '+filename)
    return {'handoff':h,'manifest':m,'handoff_sha256':handoff_sha,'manifest_sha256':manifest_sha}


def plan_catalogs(lock,bases,reviewed,revision,now):
    """Pure transformation for future reviewed draft preparation; no file output."""
    prior.validate_baseline_structure(lock,bases)
    require(set(reviewed)==set(SCOPE) and prior.hex40(revision),'all three reviewed candidates and exact installer revision required')
    require(type(now) is int,'invalid publication time')
    output={}
    for (arch,store),old in bases.items():
        require(old['published_at']<now<old['expires_at'],'prior validity window expired')
        cat=copy.deepcopy(old)
        for entry in cat['plugins']:
            name=entry['id']
            if name not in SCOPE:continue
            r=reviewed[name];h,m=r['handoff'],r['manifest']
            require(prior.hex64(r['handoff_sha256']) and prior.hex64(r['manifest_sha256']) and
                    h['id']==m['plugin_id']==name and h['version']==m['version']=='1.0.2' and
                    prior.hex40(h['source_commit']) and h['source_commit']!=entry['source_commit'],
                    'reviewed candidate identity mismatch: '+name)
            img=h['images'][arch];env=runtime_merge(name,entry,h['template'])
            require(img['release_asset']==plugin_bundle._release_image_name(name,arch) and
                    prior.image_id(img['image_id']) and prior.image_id(img['manifest_id']) and
                    img['image_id']!=img['manifest_id'] and prior.hex64(img['image_archive_sha256']) and
                    type(img['image_archive_size']) is int and 0<img['image_archive_size']<=512<<20 and
                    img['image_archive_sha256']!=entry['image_archive_sha256'] and
                    img['image_id' if store=='classic' else 'manifest_id']!=entry['image_id'],
                    'invalid or unchanged image pins: '+name)
            # Only reviewed target presentation fields plus exact version/image
            # and its optional default-deny control field. Keep production env.
            entry.update(version=h['version'],source_commit=h['source_commit'],installer_commit=revision,
                image_id=img['image_id' if store=='classic' else 'manifest_id'],
                image_archive_sha256=img['image_archive_sha256'],image_archive_size=img['image_archive_size'],
                env_user=env,display_name=m['name']+' ['+name+']',description=m['summary'])
            entry['platform']['service_plugin']['name']=entry['display_name']
            entry['platform']['service_plugin']['description']=entry['description']
            plugin_catalog.check_entry(entry)
        cat.update(release_tag=PROPOSED_TAG,version=PROPOSED_VERSION,published_at=now)
        require(len([x for x in cat['plugins'] if x['id'] not in SCOPE])==92 and
                [x['id'] for x in cat['plugins']]==[x['id'] for x in old['plugins']] and
                [x for x in cat['plugins'] if x['id'] not in SCOPE]==[x for x in old['plugins'] if x['id'] not in SCOPE] and
                {k:v for k,v in cat.items() if k not in ('plugins','release_tag','version','published_at')}==
                {k:v for k,v in old.items() if k not in ('plugins','release_tag','version','published_at')},
                'unrelated catalog or envelope data changed')
        plugin_catalog.validate_catalog_bundle(cat);output[(arch,store)]=cat
    return output



def verify_image_inventory(lock,reviewed,images):
    """Future prepare-only precondition: verify all 192 image/Agent bytes.

    This does not download or stage anything or permit signing. It must be
    called independently after all candidate evidence has been reviewed.
    """
    prior.directory(images)
    require(set(reviewed)==set(SCOPE),'all three candidates required')
    expected={n:p for n,p in lock['previous_assets'].items() if n.endswith('.tar') or n.startswith('tp-agent-linux-')}
    require(len(expected)==192 and set(expected)=={p.name for p in images.iterdir()},'wrong image/Agent input inventory')
    targets={}
    for name,r in reviewed.items():
        require(set(r['handoff']['images'])==set(ARCHES),'missing candidate architecture')
        for arch,pin in r['handoff']['images'].items():
            asset=plugin_bundle._release_image_name(name,arch)
            require(pin['release_asset']==asset and asset in expected and asset not in targets,'wrong candidate asset')
            targets[asset]={'sha256':pin['image_archive_sha256'],'size':pin['image_archive_size']}
    require(len(targets)==6 and sum(n.endswith('.tar') and n not in targets for n in expected)==184 and
            sum(n.startswith('tp-agent-linux-') for n in expected)==2,'wrong retained inventory')
    for n,pin in expected.items():
        chosen=targets.get(n,pin)
        prior.verify_asset(images/n,chosen)
    return {'candidate_archives':6,'retained_archives':184,'retained_agents':2}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--trust-root',required=True,type=Path)
    p.add_argument('--candidate',choices=SCOPE,required=True)
    p.add_argument('--directory',required=True,type=Path)
    p.add_argument('--source-repo',required=True,type=Path)
    p.add_argument('--handoff-sha256',required=True)
    p.add_argument('--manifest-sha256',required=True)
    args=p.parse_args();lock,bases=base_plan(args.trust_root)
    candidate=verify_handoff(args.candidate,args.directory,args.handoff_sha256,args.manifest_sha256,args.source_repo,bases)
    print(json.dumps({'status':'local candidate byte validation only; not staged/signed/approved',
        'base':lock['previous_tag'],'verified_baseline_entries':95,'candidate':args.candidate,
        'handoff_sha256':candidate['handoff_sha256'],'manifest_sha256':candidate['manifest_sha256'],
        'source_commit':candidate['handoff']['source_commit'],
        'stock_acceptance_receipt':candidate['handoff']['stock_acceptance_evidence']},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
