"""Reviewed P063 append-only plan; no network, writes, signing or publication."""
import copy,gzip,hashlib,io,json,re,struct,tarfile,time
from pathlib import Path
import plugin_catalog
from build_connector_catalog import require,digest,image_metadata
ROOT=Path(__file__).resolve().parents[1];PACK=ROOT/'packaging/tuya-v116-production';LOCK=ROOT/'packaging/tuya-v116-lock.json'
SOURCE='22c4b38657bfc8d9ef059c115d02aad239cf8798';TREE='aaaf4127697c8d74398c57e19f0a63a8b4f877b8';INDEX='sha256:8dbcca60b4bbf534391b58477d4c36ddba4cb7f67c57ab6994fe3a749ddf5421'
FILES={f'catalog-linux-{a}{s}.json' for a in ('amd64','arm64') for s in ('','-containerd')}
def load(p):return json.loads(p.read_text())
def sha(b):return 'sha256:'+hashlib.sha256(b).hexdigest()
def template(x):
 c=x['candidate'];p=PACK/'catalog-template.json';s=PACK/'source-template.exact.json'
 require(digest(p)==c['catalog_template_sha256'] and digest(s)==c['source_template_sha256'],'template hash mismatch')
 t=load(p);src=load(s)
 require(t['id']=='tuya-local' and t['version']=='0.1.0' and t['kind']=='service' and t['delivery']=='on-demand','wrong addition identity')
 require(t['identity']==src['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'} and t['health']==src['health']=={'port':9001,'path':'/health'} and t['entrypoint']=='/app' and t['args']==[],'runtime contract drift')
 require(t['env']==[e.replace('CONNECTOR_INSTANCE_ID=tuya-local-lab-1','CONNECTOR_INSTANCE_ID=tuya-local-1') for e in src['env']],'fixed env drift')
 require(t['platform']['binding']=='none' and t['platform']['service_identifier']==t['platform']['network_alias']=='tuya-local' and t['platform']['service_plugin']['config']==src['platform']['service_plugin']['config'] and t['platform']['service_plugin']['service_type']==2,'service route drift')
 u=t['env_user'];require(set(u)==set(src['env_user']) and all(u[k]==src['env_user'][k] for k in u if k!='TUYA_ALLOWED_CIDRS'),'owner input contract drift')
 require(all(v.get('required') is True and 'default' not in v for v in u.values()) and {k for k,v in u.items() if v.get('secret')}=={'TUYA_OWNER_DEVICE_ID_SECRET','TUYA_OWNER_LOCAL_KEY_SECRET','TUYA_OWNER_REFERENCE_SECRET'},'required secret/no-default drift')
 require(u['TUYA_ALLOWED_CIDRS']['secret'] is False and u['TUYA_ALLOWED_CIDRS'].get('pattern'),'missing CIDR validation')
 require(not set(t)&{'source_commit','installer_commit','image_id','image_platform','image_archive_sha256','image_archive_size'},'unexpected pin in template')
 return t
def lock():
 x=load(LOCK)
 require(x['schema']=='tp819-tuya-single-addition-v1' and x['only_addition_id']=='tuya-local' and (x['retained_entries'],x['result_entries'],x['retained_inputs'],x['result_assets'])==(98,99,198,208) and x['tag']=='plugin-connectors-v1.0.16' and x['catalog_version']=='1.6.12','wrong addition scope')
 c=x['candidate'];require((c['id'],c['version'],c['source_commit'],c['source_tree'],c['index_digest'])==('tuya-local','0.1.0',SOURCE,TREE,INDEX),'candidate identity drift')
 require(x['previous_release']['id']==501889382 and x['previous_release']['tag']=='plugin-connectors-v1.0.15' and x['previous_release']['target']=='18fa2778ebb1137bb839904a8566fcf566e0d480' and len(x['previous_release']['assets'])==206,'wrong prior release')
 require(x['draft']['id']==502306783 and x['draft']['initial_target']==x['initial_main']=='5e5aab81ffc8e9c1885d975187f79e02c78d2096','wrong draft')
 require(set(x['baseline_catalogs'])==FILES and set(c['images'])=={'amd64','arm64'},'wrong scope')
 pre=PACK/'candidate-archive-preflight.json';require(digest(pre)==c['preflight_sha256']=='a7044e147f07ffba6f58d08530b737217ffe6fdc0961d79f9e825951c0ee8049' and load(pre)['images']==c['images'],'actual registry preflight drift')
 names={p['release_asset'] for p in c['images'].values()};require(names==set(x['draft']['candidate_assets'])=={'tuya-local-image-linux-amd64.tar','tuya-local-image-linux-arm64.tar'} and not names&set(x['previous_release']['assets']),'asset collision')
 for a,p in c['images'].items():
  b=x['draft']['candidate_assets'][p['release_asset']]
  require(b['asset_id']=={'amd64':964775777,'arm64':964776553}[a] and b['sha256']==p['image_archive_sha256'] and b['size']==p['image_archive_size'] and b['state']=='uploaded','draft pin drift')
 template(x);return x
def baselines(x,trust):
 result={}
 for n,pin in x['baseline_catalogs'].items():
  p=PACK/n;s=PACK/(n+'.sig')
  require(digest(p)==pin['sha256']==x['previous_release']['assets'][n]['sha256'] and digest(s)==pin['signature_sha256']==x['previous_release']['assets'][n+'.sig']['sha256'],'baseline bytes drift')
  d=plugin_catalog.load_verified(p,trust)
  require(d['release_tag']=='plugin-connectors-v1.0.15' and d['version']=='1.6.11' and len({e['id'] for e in d['plugins']})==len(d['plugins'])==98,'wrong signed baseline')
  result[n]=d
 return result
def archive(path,arch,x):
 pin=x['candidate']['images'][arch]
 m=image_metadata(path,arch,'tuya-local',repo_tag=pin['repo_tag'])
 require(all(pin[k]==v for k,v in m.items()),'archive metadata drift')
 expected={'app':pin['app_sha256'],**pin['license_file_sha256']};found={};diffs=[]
 with tarfile.open(path,'r:') as t:
  desc,=json.load(t.extractfile('index.json'))['manifests'];require(desc==pin['registry_child_descriptor'],'child descriptor drift')
  manifest=json.load(t.extractfile('blobs/sha256/'+desc['digest'][7:]));require(manifest['layers']==pin['registry_layers'],'registry layers drift')
  cfg=json.load(t.extractfile('blobs/sha256/'+pin['image_id'][7:]));require(cfg['rootfs']['diff_ids']==pin['diff_ids'],'config diff IDs drift')
  for layer,expected_diff in zip(manifest['layers'],pin['diff_ids']):
   data=t.extractfile('blobs/sha256/'+layer['digest'][7:]).read();raw=gzip.decompress(data);require(sha(raw)==expected_diff,'layer diff ID drift');diffs.append(expected_diff)
   with tarfile.open(fileobj=io.BytesIO(raw)) as fs:
    for z in fs:
     n=z.name.removeprefix('./').lstrip('/')
     require(not (n in ('.wh.app','.wh.licenses') or (n.startswith('licenses/') and '.wh.' in n)),'opaque/whiteout drift')
     if n=='app' or n.startswith('licenses/'):
      require(z.isfile() or z.isdir(),'app/license type drift')
      if z.isfile():
       require(n not in found,'duplicate app/license');b=fs.extractfile(z).read();found[n]=sha(b)
       if n=='app':require(z.mode&0o005==0o005 and b[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',b,18)[0]=={'amd64':62,'arm64':183}[arch],'app ELF drift')
 require(found==expected and diffs==pin['diff_ids'],'app or notices drift')
 return pin
def planned(x,bases,revision,now):
 require(re.fullmatch('[0-9a-f]{40}',revision) and type(now) is int and max(b['published_at'] for b in bases.values())<now<min(b['expires_at'] for b in bases.values()),'revision/time drift')
 require(set(bases)==FILES,'catalog variants drift')
 t=template(x);result={}
 for n,b in bases.items():
  require(len(b['plugins'])==98 and 'tuya-local' not in {e['id'] for e in b['plugins']} and not any(e.get('platform',{}).get('service_identifier')=='tuya-local' or e.get('platform',{}).get('network_alias')=='tuya-local' for e in b['plugins']),'duplicate service or wrong prior count')
  d=copy.deepcopy(b);a='arm64' if 'arm64' in n else 'amd64';p=x['candidate']['images'][a];e=copy.deepcopy(t)
  e.update(source_commit=SOURCE,installer_commit=revision,image_id=p['manifest_id' if '-containerd' in n else 'image_id'],image_platform='linux/'+a,image_archive_sha256=p['image_archive_sha256'],image_archive_size=p['image_archive_size'])
  d['plugins'].append(e);d.update(release_tag=x['tag'],version=x['catalog_version'],published_at=now)
  require(d['plugins'][:-1]==b['plugins'] and len({z['id'] for z in d['plugins']})==len(d['plugins'])==99 and d['agent_sha256']==b['agent_sha256'] and d['expires_at']==b['expires_at'],'prior entry/agent/expiry drift')
  plugin_catalog.validate_catalog_bundle(d)
  for z in d['plugins']:plugin_catalog.check_entry(z)
  result[n]=d
 return result
