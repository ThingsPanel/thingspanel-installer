"""Exact OCPP single-ID replacement plan; no network, signing, release or Pages mutations."""
import copy,gzip,hashlib,io,json,re,struct,tarfile,time
from pathlib import Path
import plugin_catalog
import plugin_bundle
from build_connector_catalog import require,digest,image_metadata
ROOT=Path(__file__).resolve().parents[1]
PACK=ROOT/'packaging/ocpp-v119-production';LOCK=ROOT/'packaging/ocpp-v119-lock.json'
SOURCE='5df27f36ff1925394ab67f7bd8db2d1144604028';TREE='292539f7e7e1f955e66733a6e09dddbbdfb5c8d4'
MAIN='710a0a154c8e343cc3391b2717de35194bde909c';MAIN_TREE='d1e25eb8d09fc861fbea604f5dd0fae13b8d6109'
OLD_TAG='plugin-connectors-v1.0.17';TAG='plugin-connectors-v1.0.19';OLD_ID=502383656
OLD_TARGET='00befdbb85dbda98d061d66bd31707da8312c51b'
FILES={f'catalog-linux-{a}{s}.json' for a in ('amd64','arm64') for s in ('','-containerd')}
ARCHES=('amd64','arm64')
PINS={'amd64':('de455d585c588401f58f0a6f2dea5e27eb8c0dd116f222cd93ff154030a85da6',12042240,'sha256:3ded86a0e592d5d898f176ca7edbaf976c9c78186a18a3c687c8732918b200a2','sha256:68262f260153150933e119aa348db4649259615fb5931af8a763035eaf6fe5f2','sha256:7bda5884044279385b1aea8b81d413c58316ad5537cec2c8d8173a8a9844f3d2'),
'arm64':('bca9ca0c9e9e3e82382f9f560273786a1fa93afff885bc77b011d75f71f35ea6',11356160,'sha256:84f84d1e95e603363722801b57a45c33d1a6e68b4e08247ba6c1184d12648e8d','sha256:e21a2f491881d20b9006e1d30d07799499ebedd9cdc1ce3973cdf3782358327e','sha256:09fb52bd863837b6995ecd26f649ab2069ba0dd16dc650c9604b6cff99dff9dd')}
SOURCE_STOCK='62e3bb65462d29c5c035fc23e3ed4f007dcae930'
SOURCE_STOCK_SHA='b56184f5e7efb5e5278171ce0ddd43c36b82353ef57e5bda144d980be958847e'
RAW_SHA='09d0deccdeeb9c8e7e334057bbc192ce06208fc600648e58c8d73e3ee9f34ab4'
RAW_REVISION='2f27ed791e5bd0783c5b3b6506972f8caa99640a'
def load(p):return json.loads(p.read_text())
def sha(b):return 'sha256:'+hashlib.sha256(b).hexdigest()
def other99(d):
 data=(json.dumps([e for e in d['plugins'] if e['id']!='ocpp'],sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()
 return hashlib.sha256(data).hexdigest()
def plainsha(x):return isinstance(x,str) and re.fullmatch('[0-9a-f]{64}',x)
def posint(x):return type(x) is int and x>0
def template(x):
 p=PACK/'source-template.exact.json';c=x['candidate']
 require(digest(p)==c['source_template_sha256'],'source template bytes drift');t=load(p)
 require((t['id'],t['version'],t['kind'],t['delivery'])==('ocpp','2.0.0','service','on-demand'),'replacement identity drift')
 require(t['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'} and t['health']=={'port':9001,'path':'/health'} and t['entrypoint']=='/app' and t['args']==[],'runtime identity drift')
 require(t['env']==['CONNECTOR_SERVICE_IDENTIFIER=ocpp','CONNECTOR_INSTANCE_ID=ocpp-1','THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883'],'fixed environment drift')
 u=t['env_user'];require(set(u)=={'OCPP_OWNER_TENANT_ID','OCPP_OWNER_SOURCE_ID','OCPP_OWNER_PROTOCOL','OCPP_OWNER_REFERENCE_SECRET','OCPP_OWNER_STATION_ID','OCPP_OWNER_BRIDGE_ORIGIN','OCPP_OWNER_BRIDGE_TOKEN'} and {k for k,v in u.items() if v['secret']}=={'OCPP_OWNER_REFERENCE_SECRET','OCPP_OWNER_STATION_ID','OCPP_OWNER_BRIDGE_ORIGIN','OCPP_OWNER_BRIDGE_TOKEN'} and all(v.get('required') is True and 'default' not in v for v in u.values()) and u['OCPP_OWNER_REFERENCE_SECRET']['pattern']=='[0-9a-f]{64}','owner inputs/defaults drift')
 p=t['platform'];require(p['binding']=='none' and p['service_identifier']=='ocpp' and p['http_port']==9001 and p['service_plugin']['config']=={'sub_topic_prefix':'plugin/ocpp/','http_address':'{alias}:{http_port}'} and p['service_plugin']['service_type']==2 and p['service_plugin']['name']=='OCPP [ocpp]','platform route drift')
 return t
def review_inputs():
 x=load(LOCK)
 require(x['schema']=='tp819-ocpp-v119-single-replacement-v1' and x['only_replacement_id']=='ocpp' and (x['old_version'],x['new_version'],x['tag'],x['catalog_version'])==('1.0.0','2.0.0',TAG,'1.6.15'),'wrong replacement scope')
 require((x['initial_main'],x['initial_tree'])==(MAIN,MAIN_TREE) and (x['retained_entries'],x['result_entries'],x['retained_inputs'],x['result_assets'])==(99,100,200,210) and x['make_latest'] is False and x['default_activation'] is False and x['market_installability'] is False and x['engineering_only'] is True and x['baseline_strategy']=='independent-sibling-of-v117-not-v118-successor','incorrect activation/assets scope')
 p=x['previous_release'];require((p['id'],p['tag'],p['target'])==(OLD_ID,OLD_TAG,OLD_TARGET) and len(p['assets'])==210,'wrong prior release')
 require(set(x['baseline_catalogs'])==FILES and set(p['assets'])&({f for n in FILES for f in (n,n+'.sig')})=={f for n in FILES for f in (n,n+'.sig')},'wrong catalog variants')
 require(all(posint(z['asset_id']) and posint(z['size']) and plainsha(z['sha256']) for z in p['assets'].values()) and len({z['asset_id'] for z in p['assets'].values()})==210,'invalid prior asset pins')
 ap=PACK/'baseline-activation-proof.json';require(digest(ap)==x['baseline_activation_proof_sha256']=='b8e87d93924f5287d22483db5702e08df43bb5bfbd5ea137ee4e39b7ebcc10bd','prior activation proof drift')
 c=x['candidate'];require((c['id'],c['version'],c['source_commit'],c['source_tree'],c['package_run'],c['package_workflow'])==('ocpp','2.0.0',SOURCE,TREE,52678534900,'59deea66026f12386cd67e9a48b0be0f4448d509') and set(c['images'])==set(ARCHES),'candidate provenance drift')
 pre=PACK/'archive-verification.json';require(digest(pre)==c['archive_verification_sha256']=='6f45572b6f6a1883131b05730538c8fb146925bf24b493d1bc6f0fbc13e9bd54','archive preflight drift')
 priorproof=load(pre)
 for a,z in c['images'].items():
  require(tuple(z[k] for k in ('image_archive_sha256','image_archive_size','image_id','manifest_id','app_sha256'))==PINS[a] and z['release_asset']==f'ocpp-image-linux-{a}.tar' and z['release_asset'] in p['assets'],'candidate archive drift')
  ef=PACK/f'package-evidence-{a}.json';ev=load(ef)
  require(digest(ef)==z['package_evidence_sha256']==priorproof['images'][a]['evidence_sha256'] and all(z[k]==v for k,v in priorproof['images'][a].items()),'native build peer evidence drift')
  require(ev['license_file_sha256']==z['license_file_sha256'] and len(z['license_file_sha256'])==74 and sum(k.startswith('go-toolchain/') for k in z['license_file_sha256'])==11 and sum(k.startswith('oca-schemas/') and k.endswith('.json') for k in z['license_file_sha256'])==24 and z['license_file_sha256']['oca-schemas/CC-BY-ND-4.0-legalcode.txt']=='sha256:9cc97638cf0185884ac800144b6246c7772f94ff2cc70686afa9574aaea4fa2b' and ev['rootfs_diff_ids']==z['rootfs_diff_ids'] and ev['base']==z['base'] and z['rootfs_diff_ids'][:len(z['base']['runtime']['diff_ids'])]==z['base']['runtime']['diff_ids'],'actual archive license/base drift')
  require((ev['source'],ev['source_tree'],ev['run_id'],ev['workflow_revision'],ev['tag'])==(SOURCE,TREE,'52678534900',c['package_workflow'],z['tag']),'actual native build receipt drift')
 q=x['source_stock'];require((q['run'],q['job'],q['artifact'],q['sha256'],q['source_commit'])==(52676000840,163018339284,18210123323,SOURCE_STOCK_SHA,SOURCE_STOCK) and digest(PACK/'source-stock-acceptance.txt')==q['sha256'],'original source runtime stock receipt drift')
 require('exact OCPP candidate '+SOURCE_STOCK in (PACK/'source-stock-acceptance.txt').read_text() and SOURCE_STOCK!=SOURCE,'source build receipt scope drift')
 raw=x['acceptance'];amd=c['images']['amd64']
 require((raw['run'],raw['job'],raw['artifact'],raw['source_artifact'],raw['attempt'],raw['sha256'],raw['test_revision'],raw['architecture'])==(52679587282,163030166608,18211592654,18210657230,1,RAW_SHA,RAW_REVISION,'amd64'),'raw stock immutable receipt drift')
 require(raw['result']=='success' and raw['scope']=='exact-original-archive-owner-lifecycle' and raw['stock_version']=='1.4.10' and (raw['archive_sha256'],raw['image_id'],raw['manifest_id'],raw['app_sha256'])==(amd['image_archive_sha256'],amd['image_id'],amd['manifest_id'],amd['app_sha256']) and digest(PACK/'raw-acceptance.txt')==raw['sha256'],'raw stock exact accepted package drift')
 receipt=(PACK/'raw-acceptance.txt').read_text()
 require('exact OCPP candidate '+SOURCE in receipt and 'PASS native artifact 18210657230 exact AMD64 OCI/config/archive/tag; no candidate rebuild' in receipt and 'PASS GATE native installed rootless package source=63 toolchain=11 total=74' in receipt and amd['app_sha256'].removeprefix('sha256:') in receipt and amd['image_id'] in receipt,'raw stock receipt body drift')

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
  require(d['release_tag']==OLD_TAG and d['version']=='1.6.13' and len(ids)==len(set(ids))==100 and ids.count('ocpp')==1 and {'nexblue-cloud','tuya-local','dali2','sunspec'}<=set(ids) and next(o for o in d['plugins'] if o['id']=='sunspec')['version']=='1.0.0','wrong prior entries')
  require(d['agent_sha256']==pin['agent_sha256'] and other99(d)==pin['other99_sha256'],'old Agent/99 entries drift')
  plugin_bundle._validate_catalog(d,d['target_platform'])
  out[n]=d
 return out
def archive(path,a,x):
 z=x['candidate']['images'][a]
 m=image_metadata(path,a,'ocpp',repo_tag=z['tag']);require(all(z[k]==v for k,v in m.items()),'official archive metadata drift')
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
 require(found==expected,'executable or exact 74 licenses drift');return z
def planned(x,bases,revision,now):
 require(re.fullmatch('[0-9a-f]{40}',revision) and type(now) is int and max(b['published_at'] for b in bases.values())<now<min(b['expires_at'] for b in bases.values()),'revision/time drift')
 require(set(bases)==FILES,'wrong catalog variants');t=template(x);result={}
 for n,b in bases.items():
  d=copy.deepcopy(b);a='arm64' if 'arm64' in n else 'amd64';z=x['candidate']['images'][a]
  ids=[e['id'] for e in b['plugins']];require(len(ids)==len(set(ids))==100 and ids.count('ocpp')==1,'replacement ID drift')
  require(other99(b)==x['baseline_catalogs'][n]['other99_sha256'],'other99 entries drift')
  i=ids.index('ocpp');e=copy.deepcopy(b['plugins'][i])
  require(e['version']=='1.0.0' and e['env']==t['env']+['SERVICE_SYNC_INTERVAL=10s'] and all(e[k]==t[k] for k in ('id','kind','entrypoint','args','health','identity','delivery')) and not e.get('env_user'),'prior OCPP contract drift')
  platform=copy.deepcopy(e['platform']);platform['service_plugin']['description']=t['description'];require(platform==t['platform'],'updated platform route drift')
  e.update(version='2.0.0',source_commit=SOURCE,installer_commit=revision,description=t['description'],platform=platform,env_user=t['env_user'],image_id=z['manifest_id' if '-containerd' in n else 'image_id'],image_platform='linux/'+a,image_archive_sha256=z['image_archive_sha256'],image_archive_size=z['image_archive_size'])
  d['plugins'][i]=e;d.update(release_tag=TAG,version='1.6.15',published_at=now)
  require([q['id'] for q in d['plugins']]==ids and d['plugins'][:i]==b['plugins'][:i] and d['plugins'][i+1:]==b['plugins'][i+1:] and d['agent_sha256']==b['agent_sha256'] and d['expires_at']==b['expires_at'],'99 retained entries/Agent/expiry drift')
  plugin_bundle._validate_catalog(d,'linux/'+a)
  result[n]=d
 return result
