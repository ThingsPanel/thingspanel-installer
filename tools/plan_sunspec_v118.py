"""Exact SunSpec single-ID replacement plan; no network, signing, release or Pages mutations."""
import copy,gzip,hashlib,io,json,re,struct,tarfile,time
from pathlib import Path
import plugin_catalog
import plugin_bundle
from build_connector_catalog import require,digest,image_metadata
ROOT=Path(__file__).resolve().parents[1]
PACK=ROOT/'packaging/sunspec-v118-production';LOCK=ROOT/'packaging/sunspec-v118-lock.json'
SOURCE='a83ebf174b585e13286b8b406effcd0e74cd046c';TREE='892cdb7c903ff9bf6fe93499ea6488be12c9d4d5'
MAIN='7a8cc68d503186159cf0016970fbe1a91de31cc0';MAIN_TREE='a2a2b0b0d337309698531ebd35c4558fe097a1b8'
OLD_TAG='plugin-connectors-v1.0.17';TAG='plugin-connectors-v1.0.18';OLD_ID=502383656
OLD_TARGET='00befdbb85dbda98d061d66bd31707da8312c51b'
FILES={f'catalog-linux-{a}{s}.json' for a in ('amd64','arm64') for s in ('','-containerd')}
ARCHES=('amd64','arm64')
PINS={'amd64':('85af2340a768ce0139c1f34a40cfc920070eda6bd34fa7d9e6884bfe01cd845e',11571200,'sha256:01d8ea4610b1e2e7a7ce2ff6c1a1af09055dc43c50608eebec09222da4b370fa','sha256:1c2c4f1ad6c2fcddaddbd2bcaf3de1e0057a0b113eed724062012a32dd9b1d93','sha256:f2f719e9cd0f31570204c54c416c5b9e86276d65bb662330651d9179eff73c6b'),
'arm64':('a8d65a3927c09174d50697c2cfadead2359666728dfc98b371d913eb3a2f244a',11028480,'sha256:c3d93a6b329421cf0220f0762f1cc937068bc046745cc2c93c7b3c1e21c0c414','sha256:0d5361f49a3d5d6ccabcbfdfdb078a549b31dc811cb9fa582696f53b66537a8d','sha256:b25153bafe312b8f157b121d48f1bbf552426cae7a0d505cb6a9f803a0c317ea')}
def load(p):return json.loads(p.read_text())
def sha(b):return 'sha256:'+hashlib.sha256(b).hexdigest()
def plainsha(x):return isinstance(x,str) and re.fullmatch('[0-9a-f]{64}',x)
def posint(x):return type(x) is int and x>0
def template(x):
 p=PACK/'source-template.exact.json';c=x['candidate']
 require(digest(p)==c['source_template_sha256'],'source template bytes drift');t=load(p)
 require((t['id'],t['version'],t['kind'],t['delivery'])==('sunspec','2.0.0','service','on-demand'),'replacement identity drift')
 require(t['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'} and t['health']=={'port':9001,'path':'/health'} and t['entrypoint']=='/app' and t['args']==[],'runtime identity drift')
 require(t['env']==['CONNECTOR_SERVICE_IDENTIFIER=sunspec','CONNECTOR_INSTANCE_ID=sunspec-1','THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883'],'fixed environment drift')
 u=t['env_user'];require(set(u)=={'SUNSPEC_OWNER_TENANT_ID','SUNSPEC_OWNER_REFERENCE_SECRET','SUNSPEC_OWNER_TARGET_JSON'} and {k for k,v in u.items() if v['secret']}=={'SUNSPEC_OWNER_REFERENCE_SECRET','SUNSPEC_OWNER_TARGET_JSON'} and all(v.get('required') is True and 'default' not in v for v in u.values()) and u['SUNSPEC_OWNER_REFERENCE_SECRET']['pattern']=='[0-9a-f]{64}','owner inputs/defaults drift')
 p=t['platform'];require(p['binding']=='none' and p['service_identifier']=='sunspec' and p['http_port']==9001 and p['service_plugin']['config']=={'sub_topic_prefix':'plugin/sunspec/','http_address':'{alias}:{http_port}'} and p['service_plugin']['service_type']==2 and p['service_plugin']['name']=='SunSpec Modbus [sunspec]','platform route drift')
 return t
def review_inputs():
 x=load(LOCK)
 require(x['schema']=='tp819-sunspec-v118-single-replacement-v1' and x['only_replacement_id']=='sunspec' and (x['old_version'],x['new_version'],x['tag'],x['catalog_version'])==('1.0.0','2.0.0',TAG,'1.6.14'),'wrong replacement scope')
 require((x['initial_main'],x['initial_tree'])==(MAIN,MAIN_TREE) and (x['retained_entries'],x['result_entries'],x['retained_inputs'],x['result_assets'])==(99,100,200,210) and x['make_latest'] is False and x['default_activation'] is False and x['market_installability'] is False,'incorrect activation/assets scope')
 p=x['previous_release'];require((p['id'],p['tag'],p['target'])==(OLD_ID,OLD_TAG,OLD_TARGET) and len(p['assets'])==210,'wrong prior release')
 require(set(x['baseline_catalogs'])==FILES and set(p['assets'])&({f for n in FILES for f in (n,n+'.sig')})=={f for n in FILES for f in (n,n+'.sig')},'wrong catalog variants')
 require(all(posint(z['asset_id']) and posint(z['size']) and plainsha(z['sha256']) for z in p['assets'].values()) and len({z['asset_id'] for z in p['assets'].values()})==210,'invalid prior asset pins')
 ap=PACK/'baseline-activation-proof.json';require(digest(ap)==x['baseline_activation_proof_sha256']=='b8e87d93924f5287d22483db5702e08df43bb5bfbd5ea137ee4e39b7ebcc10bd','prior activation proof drift')
 c=x['candidate'];require((c['id'],c['version'],c['source_commit'],c['source_tree'],c['package_run'],c['package_workflow'])==('sunspec','2.0.0',SOURCE,TREE,52675506726,'d01b8b1eedb0e76b1820bc0f7ee1d1e61fc8df60') and set(c['images'])==set(ARCHES),'candidate provenance drift')
 pre=PACK/'archive-verification.json';require(digest(pre)==c['archive_verification_sha256']=='19c0156b872eaf5c25da3d7c142376598cb5c1892fd6b35ce7369f6b1d58e76c','archive preflight drift')
 priorproof=load(pre)
 for a,z in c['images'].items():
  require(tuple(z[k] for k in ('image_archive_sha256','image_archive_size','image_id','manifest_id','app_sha256'))==PINS[a] and z['release_asset']==f'sunspec-image-linux-{a}.tar' and z['release_asset'] in p['assets'],'candidate archive drift')
  ef=PACK/f'package-evidence-{a}.json';ev=load(ef)
  require(digest(ef)==z['package_evidence_sha256']==priorproof['images'][a]['evidence_sha256'] and all(z[k]==v for k,v in priorproof['images'][a].items()),'native build peer evidence drift')
  require(ev['license_file_sha256']==z['license_file_sha256'] and len(z['license_file_sha256'])==64 and ev['rootfs_diff_ids']==z['rootfs_diff_ids'] and ev['base']==z['base'] and z['rootfs_diff_ids'][:len(z['base']['runtime']['diff_ids'])]==z['base']['runtime']['diff_ids'],'actual archive license/base drift')
  require((ev['source'],ev['source_tree'],ev['run_id'],ev['workflow_revision'],ev['tag'])==(SOURCE,TREE,'52675506726',c['package_workflow'],z['tag']),'actual native build receipt drift')
 q=x['source_stock'];require((q['run'],q['job'],q['artifact'],q['sha256'])==(52675506607,163016723659,18210152416,'cf1e7b303d5ad3b711dfeed057575e6b0c4dc51052b1a428fd789aa27e27cc9c') and digest(PACK/'source-stock-acceptance.txt')==q['sha256'],'source-build stock receipt drift')
 template(x);return x
def lock():
 x=review_inputs()
 require(x['status']=='FINAL_REVIEWED_INPUTS','HOLD: root must approve actual exact original-package stock and numeric draft assets')
 d=x['draft'];require(isinstance(d,dict) and posint(d['id']) and d['id']!=OLD_ID and d['initial_target']==MAIN,'missing actual new numeric draft')
 cp={p['release_asset']:p for p in x['candidate']['images'].values()}
 require(set(d['candidate_assets'])==set(cp),'draft candidate set drift')
 ids=set()
 for n,p in cp.items():
  b=d['candidate_assets'][n];require(posint(b['asset_id']) and b['asset_id'] not in ids and b['asset_id'] not in {z['asset_id'] for z in x['previous_release']['assets'].values()} and b['sha256']==p['image_archive_sha256'] and b['size']==p['image_archive_size'] and b['state']=='uploaded','actual draft candidate pin drift')
  ids.add(b['asset_id'])
 a=x['acceptance'];require(isinstance(a,dict) and all(posint(a[k]) for k in ('run','job','artifact','attempt')) and a['result']=='success' and a['stock_version']=='1.4.10' and a['scope']=='exact-original-archive-owner-lifecycle' and re.fullmatch('[0-9a-f]{40}',a['test_revision']),'actual raw stock result missing')
 amd=x['candidate']['images']['amd64']
 require((a['archive_sha256'],a['image_id'],a['manifest_id'],a['app_sha256'])==(amd['image_archive_sha256'],amd['image_id'],amd['manifest_id'],amd['app_sha256']) and plainsha(a['sha256']) and digest(PACK/'raw-acceptance.txt')==a['sha256'],'exact original native package stock receipt drift')
 return x
def baselines(x,trust):
 out={}
 for n, pin in x['baseline_catalogs'].items():
  f=PACK/n;s=PACK/(n+'.sig')
  require(digest(f)==pin['sha256']==x['previous_release']['assets'][n]['sha256'] and digest(s)==pin['signature_sha256']==x['previous_release']['assets'][n+'.sig']['sha256'],'old signed bytes drift')
  d=plugin_catalog.load_verified(f,trust)
  ids=[e['id'] for e in d['plugins']]
  require(d['release_tag']==OLD_TAG and d['version']=='1.6.13' and len(ids)==len(set(ids))==100 and ids.count('sunspec')==1 and {'nexblue-cloud','tuya-local','dali2'}<=set(ids),'wrong prior entries')
  require(d['agent_sha256']==pin['agent_sha256'],'old Agent drift')
  plugin_bundle._validate_catalog(d,d['target_platform'])
  out[n]=d
 return out
def archive(path,a,x):
 z=x['candidate']['images'][a]
 m=image_metadata(path,a,'sunspec',repo_tag=z['tag']);require(all(z[k]==v for k,v in m.items()),'official archive metadata drift')
 expected={'app':z['app_sha256'],**{'licenses/'+k:v for k,v in z['license_file_sha256'].items()}};found={}
 with tarfile.open(path,'r:') as t:
  desc,=json.load(t.extractfile('index.json'))['manifests'];require(desc['digest']==z['manifest_id'],'OCI child drift')
  mf=json.load(t.extractfile('blobs/sha256/'+desc['digest'][7:]));cfg=json.load(t.extractfile('blobs/sha256/'+z['image_id'][7:]));diffs=cfg['rootfs']['diff_ids']
  require(diffs==z['rootfs_diff_ids'] and len(diffs)==len(mf['layers']) and diffs[:len(z['base']['runtime']['diff_ids'])]==z['base']['runtime']['diff_ids'],'runtime base layer drift')
  for layer,diff in zip(mf['layers'],diffs):
   raw=t.extractfile('blobs/sha256/'+layer['digest'][7:]).read()
   if layer['mediaType'].endswith(('gzip','+gzip')):raw=gzip.decompress(raw)
   require(sha(raw)==diff,'layer diff identity drift')
   with tarfile.open(fileobj=io.BytesIO(raw)) as fs:
    for f in fs:
     n=f.name.removeprefix('./').lstrip('/')
     require(n not in ('.wh.app','.wh.licenses') and not (n.startswith('licenses/') and '.wh.' in n),'package whiteout drift')
     if n in ('app','licenses') or n.startswith('licenses/'):
      require(f.isfile() or f.isdir(),'package file type drift')
      if f.isfile():
       require(n not in found,'duplicate app/license path');b=fs.extractfile(f).read();found[n]=sha(b)
       if n=='app':require(f.mode&0o005==0o005 and b[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',b,18)[0]=={'amd64':62,'arm64':183}[a],'app ELF drift')
       else:require(f.mode&4,'license unreadable')
 require(found==expected,'executable or exact 64 licenses drift');return z
def planned(x,bases,revision,now):
 require(re.fullmatch('[0-9a-f]{40}',revision) and type(now) is int and max(b['published_at'] for b in bases.values())<now<min(b['expires_at'] for b in bases.values()),'revision/time drift')
 require(set(bases)==FILES,'wrong catalog variants');t=template(x);result={}
 for n,b in bases.items():
  d=copy.deepcopy(b);a='arm64' if 'arm64' in n else 'amd64';z=x['candidate']['images'][a]
  ids=[e['id'] for e in b['plugins']];require(len(ids)==len(set(ids))==100 and ids.count('sunspec')==1,'replacement ID drift')
  i=ids.index('sunspec');e=copy.deepcopy(b['plugins'][i])
  require(e['version']=='1.0.0' and e['env']==t['env']+['SERVICE_SYNC_INTERVAL=10s'] and all(e[k]==t[k] for k in ('id','kind','entrypoint','args','health','identity','delivery')) and not e.get('env_user'),'prior SunSpec contract drift')
  platform=copy.deepcopy(e['platform']);platform['service_plugin']['description']=t['description'];require(platform==t['platform'],'updated platform route drift')
  e.update(version='2.0.0',source_commit=SOURCE,installer_commit=revision,description=t['description'],platform=platform,env_user=t['env_user'],image_id=z['manifest_id' if '-containerd' in n else 'image_id'],image_platform='linux/'+a,image_archive_sha256=z['image_archive_sha256'],image_archive_size=z['image_archive_size'])
  d['plugins'][i]=e;d.update(release_tag=TAG,version='1.6.14',published_at=now)
  require([q['id'] for q in d['plugins']]==ids and d['plugins'][:i]==b['plugins'][:i] and d['plugins'][i+1:]==b['plugins'][i+1:] and d['agent_sha256']==b['agent_sha256'] and d['expires_at']==b['expires_at'],'99 retained entries/Agent/expiry drift')
  plugin_bundle._validate_catalog(d,'linux/'+a)
  result[n]=d
 return result
