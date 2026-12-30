"""Reviewed P079 append-only plan; no network, writes, signing or publication."""
import copy,gzip,hashlib,io,json,re,struct,tarfile,time
from pathlib import Path
import plugin_catalog
from build_connector_catalog import require,digest,image_metadata
ROOT=Path(__file__).resolve().parents[1];PACK=ROOT/'packaging/nexblue-production';LOCK=ROOT/'packaging/nexblue-lock.json'
SOURCE='61c7906cd9604da32d4e8b18fbd48b6341976e91';TREE='bb8271a2a0d6a3a860acab669ee1da1cf1c72ceb';INDEX='sha256:57f296939e3fce563a660a182ba018bf7e5892355dde2ec3132a4b7d0b6b76e9'
FILES={f'catalog-linux-{a}{s}.json' for a in ('amd64','arm64') for s in ('','-containerd')}
def load(p):return json.loads(p.read_text())
def sha(b):return 'sha256:'+hashlib.sha256(b).hexdigest()
def template(x):
 c=x['candidate'];p=PACK/'catalog-template.json';s=PACK/'source-template.exact.json'
 require(digest(p)==c['catalog_template_sha256'] and digest(s)==c['source_template_sha256'],'template hash mismatch')
 t=load(p);src=load(s)
 require(t['id']=='nexblue-cloud' and t['version']=='0.1.0' and t['kind']=='service' and t['delivery']=='on-demand','wrong addition identity')
 require(t['identity']==src['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'} and t['health']==src['health']=={'port':9001,'path':'/health'} and t['entrypoint']=='/app' and t['args']==[],'runtime contract drift')
 require(t['env']==src['env'],'fixed env drift')
 require(t['platform']['binding']=='none' and t['platform']['service_identifier']==t['platform']['network_alias']=='nexblue-cloud' and t['platform']['service_plugin']['config']==src['platform']['service_plugin']['config'] and t['platform']['service_plugin']['service_type']==2,'service route drift')
 u=t['env_user'];require(u==src['env_user'],'owner input contract drift')
 require(all(v.get('required') is True and 'default' not in v for v in u.values()) and {k for k,v in u.items() if v.get('secret')}=={'NEXBLUE_OWNER_USERNAME_SECRET','NEXBLUE_OWNER_PASSWORD','NEXBLUE_OWNER_SERIAL_SECRET','NEXBLUE_OWNER_REFERENCE_SECRET'},'required secret/no-default drift')
 require(set(u)=={'NEXBLUE_OWNER_USERNAME_SECRET','NEXBLUE_OWNER_PASSWORD','NEXBLUE_OWNER_SERIAL_SECRET','NEXBLUE_OWNER_REFERENCE_SECRET','NEXBLUE_OWNER_TENANT_ID','NEXBLUE_SELF_USE_CONFIRMED'} and u['NEXBLUE_OWNER_TENANT_ID']['secret'] is False and u['NEXBLUE_SELF_USE_CONFIRMED']==src['env_user']['NEXBLUE_SELF_USE_CONFIRMED'] and u['NEXBLUE_SELF_USE_CONFIRMED']['pattern']=='true' and u['NEXBLUE_OWNER_REFERENCE_SECRET']['pattern']=='[0-9a-f]{64}','owner authorization drift')
 require(t=={k:v for k,v in src.items() if k not in {'image_id','image_platform'}},'exact production template drift')
 require(not set(t)&{'source_commit','installer_commit','image_id','image_platform','image_archive_sha256','image_archive_size'},'unexpected pin in template')
 return t
def review_inputs():
 x=load(LOCK)
 require(x['schema']=='tp819-nexblue-single-addition-v1' and x['only_addition_id']=='nexblue-cloud' and (x['retained_entries'],x['result_entries'],x['retained_inputs'],x['result_assets'])==(99,100,200,210),'wrong addition scope')
 c=x['candidate'];require((c['id'],c['version'],c['source_commit'],c['source_tree'],c['index_digest'])==('nexblue-cloud','0.1.0',SOURCE,TREE,INDEX),'candidate identity drift')
 require(x['previous_release']['id']==502306783 and x['previous_release']['tag']=='plugin-connectors-v1.0.16' and x['previous_release']['target']=='7b46b34c86c944c19f4fdcc2048d528e638997f1' and len(x['previous_release']['assets'])==208,'wrong prior release')
 require(set(x['baseline_catalogs'])==FILES and set(c['images'])=={'amd64','arm64'},'wrong scope')
 pre=PACK/'candidate-archive-preflight.json';require(digest(pre)==c['preflight_sha256']=='5dd39c162210b7df26be4ff877da48bd754b0626be930eafe5b4645124b55940' and load(pre)['images']==c['images'],'actual registry preflight drift')
 names={p['release_asset'] for p in c['images'].values()};require(names=={'nexblue-cloud-image-linux-amd64.tar','nexblue-cloud-image-linux-arm64.tar'} and not names&set(x['previous_release']['assets']),'asset collision')
 a=x['acceptance'];require(a['run']==52520332945 and a['test_revision']=='58cd995bc81e0e507ad79405a58d99f37b6c10cc','test receipt identity drift')
 require((a['raw']['attempt'],a['raw']['job'],a['raw']['artifact'],a['raw']['sha256'])==(2,162492782484,18144213830,'1aeae268ebeaca34139b2cdfbdcc5277001a61a22118505af6001f431d59f06b') and digest(PACK/'raw2-acceptance.txt')==a['raw']['sha256'],'raw stock receipt drift')
 require((a['fixture']['attempt'],a['fixture']['job'],a['fixture']['artifact'],a['fixture']['sha256'])==(1,162487884272,18144517023,'2592bb2b71a767a13c3c4beb20cf8c2c30041078b26ca5150594591ed6aab3b1') and digest(PACK/'fixture-acceptance.txt')==a['fixture']['sha256'],'fixture stock receipt drift')
 template(x);return x
def lock():
 x=review_inputs()
 # HOLD file is unusable for any publication operation; populated only after
 # live baseline matches v116, fresh tag reviewed and actual draft readback.
 require(x['status']=='FINAL_REVIEWED_INPUTS' and x['tag']=='plugin-connectors-v1.0.17' and x['catalog_version']=='1.6.13' and x['initial_main']=='ecc232676c5223cb23523cafa9d78deae8773e91','HOLD: fresh actual release/draft review required')
 d=x['draft'];require(isinstance(d,dict) and d['id']==502383656 and d['initial_target']==x['initial_main'],'wrong draft')
 names={p['release_asset'] for p in x['candidate']['images'].values()};require(names==set(d['candidate_assets']),'draft candidate input set drift')
 ids=set()
 for p in x['candidate']['images'].values():
  b=d['candidate_assets'][p['release_asset']]
  require(b['asset_id']=={'nexblue-cloud-image-linux-amd64.tar':965080217,'nexblue-cloud-image-linux-arm64.tar':965080900}[p['release_asset']] and b['asset_id'] not in ids and b['sha256']==p['image_archive_sha256'] and b['size']==p['image_archive_size'] and b['state']=='uploaded','draft pin drift')
  ids.add(b['asset_id'])
 return x
def baselines(x,trust):
 result={}
 for n,pin in x['baseline_catalogs'].items():
  p=PACK/n;s=PACK/(n+'.sig')
  require(digest(p)==pin['sha256']==x['previous_release']['assets'][n]['sha256'] and digest(s)==pin['signature_sha256']==x['previous_release']['assets'][n+'.sig']['sha256'],'baseline bytes drift')
  d=plugin_catalog.load_verified(p,trust)
  require(d['release_tag']=='plugin-connectors-v1.0.16' and d['version']=='1.6.12' and len({e['id'] for e in d['plugins']})==len(d['plugins'])==99 and {'tuya-local','dali2'}<={e['id'] for e in d['plugins']},'wrong signed baseline')
  result[n]=d
 return result
def archive(path,arch,x):
 pin=x['candidate']['images'][arch]
 m=image_metadata(path,arch,'nexblue-cloud',repo_tag=pin['repo_tag'])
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
  require(len(b['plugins'])==99 and 'nexblue-cloud' not in {e['id'] for e in b['plugins']} and not any(e.get('platform',{}).get('service_identifier')=='nexblue-cloud' or e.get('platform',{}).get('network_alias')=='nexblue-cloud' for e in b['plugins']),'duplicate service or wrong prior count')
  d=copy.deepcopy(b);a='arm64' if 'arm64' in n else 'amd64';p=x['candidate']['images'][a];e=copy.deepcopy(t)
  e.update(source_commit=SOURCE,installer_commit=revision,image_id=p['manifest_id' if '-containerd' in n else 'image_id'],image_platform='linux/'+a,image_archive_sha256=p['image_archive_sha256'],image_archive_size=p['image_archive_size'])
  d['plugins'].append(e);d.update(release_tag=x['tag'],version=x['catalog_version'],published_at=now)
  require(d['plugins'][:-1]==b['plugins'] and len({z['id'] for z in d['plugins']})==len(d['plugins'])==100 and d['agent_sha256']==b['agent_sha256'] and d['expires_at']==b['expires_at'],'prior entry/agent/expiry drift')
  plugin_catalog.validate_catalog_bundle(d)
  for z in d['plugins']:plugin_catalog.check_entry(z)
  result[n]=d
 return result
