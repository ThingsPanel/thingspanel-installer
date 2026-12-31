"""Validate one reviewed P014 replacement against signed v117. No signing or network."""
import copy, gzip, hashlib, io, json, re, struct, tarfile
from pathlib import Path
import plugin_catalog, plugin_bundle
from build_connector_catalog import require, digest, image_metadata
ROOT=Path(__file__).resolve().parents[1]
PACK=ROOT/'packaging/p014-v120-production'; LOCK=ROOT/'packaging/p014-v120-lock.json'
BASE=ROOT/'plugins/connectors'; OLD_TAG='plugin-connectors-v1.0.17'; TAG='plugin-connectors-v1.0.20'; OLD_ID=502383656; OLD_TARGET='00befdbb85dbda98d061d66bd31707da8312c51b'
ID='energy-data'; SOURCE='197e2129a85c1a335c4b3f497a27244093461b5a'; TREE='aa98cb82f7e06b1d4cad9af9905e0e153b4be5eb'; INDEX='ghcr.io/thingspanel/thingspanel-connector-energy-data@sha256:01276571aed57346059321d95cacbd3ccf9c6b207e7474cfc1bbed2610a41563'
TRUST='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'; INITIAL='816648d74c2f28d299889ed6f595d2fa18c6672d'; INITIAL_TREE='bbb3aafcbbf509e200223ae69431c50ccf03d671'
FILES={f'catalog-linux-{a}{s}.json' for a in ('amd64','arm64') for s in ('','-containerd')}; ARCHES=('amd64','arm64')
PINS={'amd64':('e1734314fc7a37cce24029acf58dc2aefafd4f4d4cef8723742f4ff8dba45013',6871040,'sha256:3060431789ea2a3d8c7d9d9e96ca94907c036d685102d4652733e154814b236e','sha256:caf864537bfe3d8cbaa32212e50f7f3226aba605cca88afcff4b4ab90e8ff51d','d40549b781d1acc0afdd7c5f5fddff7d0edfe7ab3d45532da0722707524df6c2'),'arm64':('ef0f1fe7725a7f613e1f102547e99533502fecb37221777aa1a1626756c64b7e',7116800,'sha256:90aadf19ff9bac01526b0cfefdf35e64374326c50ea5e7fa06e9a49c62ff2c0b','sha256:2b071e4647af43a62f96833d8dfde9ef2d928e4567520949f3d391b039f2c538','fa4a0cda69961e6579ff5aec304e9c49b2a6221ea727c8c7e4a3223c8722918b')}
EVIDENCE={'archive-verification.json':'254b35bd3e08162c6a6f195ddd1150ae8ae5224c103d4cd02cc41d2076f690f1','final-stock-summary.json':'aa1c332d74fb7bf0f951eb931cb8ef576784020eb161f68dd9d8aadcde211b62','package-evidence.json':'0837b4f536218a98e23efd2e6522b8375121cfb011e0eb0958defb96a277858e','market-version-preflight.json':'67a21b8d5625659454ae4887dc6317e97fe58f1db824cbe3d1b5329db1d3813a','raw-stock-acceptance.txt':'b0d6e98a6246905ddab8ccc831c8bb04a1703e036c17f2fceb391cb8b15baaf9','d006-stock-acceptance.txt':'1a4ff9ce6e03a47b8c8f43aa7187d1985049d24c77d9972802c00b03b428cf92','reviewed-stock-acceptance.txt':'0fb3059e5630a9f9c3e396edaf9e98d3cf65a18be299185acc8d7ee1b8bb9119'}
ALLOWED={'version','source_commit','installer_commit','image_id','image_archive_sha256','image_archive_size'}
def plainsha(v):return isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) is not None
def posint(v):return type(v) is int and v>0
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(v):return sha(json.dumps(v,sort_keys=True,separators=(',',':')).encode())
def other99(v):return canon([e for e in v['plugins'] if e['id']!=ID])
def load(p):return json.loads(p.read_text())
def lock():
 x=load(LOCK)
 require(x['schema']=='tp819-p014-v120-reviewed-single-replacement-v1' and x['only_replacement_id']==ID and (x['old_version'],x['new_version'],x['tag'],x['catalog_version'])==('1.0.2','1.0.3',TAG,'1.6.16'),'wrong exact replacement')
 require((x['initial_main'],x['initial_tree'])==(INITIAL,INITIAL_TREE) and (x['retained_entries'],x['result_entries'],x['retained_inputs'],x['result_assets'])==(99,100,200,210) and x['make_latest'] is False and x['default_activation'] is False,'wrong draft-only scope')
 require(x['evidence']==EVIDENCE and all(digest(PACK/n)==h for n,h in EVIDENCE.items()),'immutable gate evidence drift')
 s=load(PACK/'final-stock-summary.json');require(s['run_id']==52887606696 and s['attempt']==1 and s['head_sha']=='aaf8ec3c26431376634c3bed468e1869c0a6b692' and s['conclusion']=='success' and s['all_three_lanes_verified_official_artifact_digest'] is True,'actual final three-gate receipt absent')
 require({z['lane'] for z in s['lanes']}=={'raw','d006','reviewed'} and all(z['status']=='success' and z['acceptance_sha256']==EVIDENCE[z['lane']+'-stock-acceptance.txt'] for z in s['lanes']),'final gate lane drift')
 raw=(PACK/'raw-stock-acceptance.txt').read_text();w=(PACK/'d006-stock-acceptance.txt').read_text();v=(PACK/'reviewed-stock-acceptance.txt').read_text()
 require('PASS actual running original image config and app bytes exactly match approved immutable candidate' in raw and 'PASS D006 exactly one source GET' in w and 'PASS exact combined package D006 first-sequence single-source synthetic stock baseline' in w and 'PASS reviewed invalid license rejected' in v and all(f'PASS reviewed {a} unbound device discovery' in v for a in ('DE-LU','DK1','DK2')) and 'PASS D008 two synthetic contracts' in v,'final exact stock acceptance markers drift')
 inp=s['approved_candidate_inputs'];require(inp=={'candidate_index':INDEX.split('@')[1],'candidate_amd64_child':PINS['amd64'][3],'candidate_amd64_config':PINS['amd64'][2],'candidate_amd64_app_sha256':PINS['amd64'][4],'candidate_version':'1.0.3'},'final matrix candidate identity drift')
 q=load(PACK/'package-evidence.json');rec=load(PACK/'archive-verification.json');require(q['image']==rec['public_index']==INDEX and q['source']==rec['source_commit']==SOURCE and q['tree']==rec['source_tree']==TREE,'candidate source evidence drift')
 c=x['candidate'];require((c['id'],c['version'],c['source_commit'],c['source_tree'],c['public_index'],c['package_run'],c['archive_preflight_sha256'])==(ID,'1.0.3',SOURCE,TREE,INDEX,52886843907,EVIDENCE['archive-verification.json']) and set(c['images'])==set(ARCHES),'candidate lock drift')
 for a,z in c['images'].items():
  require(tuple(z[k] for k in ('image_archive_sha256','image_archive_size','image_id','manifest_id','app_sha256'))==PINS[a] and z['release_asset']==f'{ID}-image-linux-{a}.tar' and all(rec['images'][a][k]==v for k,v in z.items()),'exact archive provenance drift')
  require(z['actual_user']=='65534:65534' and len(z['license_file_sha256'])==12,'UID/license scope drift')
 p=x['previous_release'];require((p['id'],p['tag'],p['target'])==(OLD_ID,OLD_TAG,OLD_TARGET) and len(p['assets'])==210 and set(x['baseline_catalogs'])==FILES,'wrong prior signed baseline')
 require(all(posint(z['asset_id']) and posint(z['size']) and plainsha(z['sha256']) for z in p['assets'].values()) and len({z['asset_id'] for z in p['assets'].values()})==210,'invalid prior asset pins')
 d=x['draft'];require(posint(d['id']) and set(d['candidate_assets'])=={f'{ID}-image-linux-{a}.tar' for a in ARCHES},'wrong exact draft IDs')
 for a,z in c['images'].items():
  b=d['candidate_assets'][z['release_asset']];require(posint(b['asset_id']) and b['sha256']==z['image_archive_sha256'] and b['size']==z['image_archive_size'],'draft candidate asset pin drift')
 return x

def baselines(x,trust):
 require(digest(trust)==TRUST,'stock public trust root mismatch');out={}
 for n,p in x['baseline_catalogs'].items():
  f=BASE/n;s=BASE/(n+'.sig');a=x['previous_release']['assets'];require(digest(f)==p['catalog_sha256']==a[n]['sha256'] and digest(s)==p['signature_sha256']==a[n+'.sig']['sha256'],'signed baseline bytes drift')
  d=plugin_catalog.load_verified(f,trust);ids=[v['id'] for v in d['plugins']];require(d['release_tag']==OLD_TAG and d['version']=='1.6.13' and len(ids)==len(set(ids))==100 and ids.count(ID)==1 and other99(d)==p['other_99_canonical_sha256'] and d['plugins'][ids.index(ID)]==p['p014'] and d['agent_sha256']==p['agent_sha256'],'prior exact catalog scope drift')
  plugin_bundle._validate_catalog(d,d['target_platform']);out[n]=d
 return out

def archive(path,a,x):
 z=x['candidate']['images'][a];m=image_metadata(path,a,ID,entrypoint='/app',repo_tag=z['repo_tag'],managed_repositories=False);require(all(z[k]==v for k,v in m.items()),'exact original archive metadata drift')
 # The archive bytes have already been independently inspected; repeat exact app/license contents from both archs.
 found={};expected={'app':z['app_sha256'],**z['license_file_sha256']}
 with tarfile.open(path,'r:') as t:
  m=json.load(t.extractfile('manifest.json'))[0];cfg=json.load(t.extractfile(m['Config']));require(cfg['architecture']==a and cfg['os']=='linux' and cfg['config']['User']=='65534:65534' and cfg['config']['Entrypoint']==['/app'] and cfg['rootfs']['diff_ids']==z['diff_ids'],'archive raw config drift')
  for name in m['Layers']:
   with tarfile.open(fileobj=io.BytesIO(t.extractfile(name).read()),mode='r:*') as f:
    for b in f:
     n=b.name.removeprefix('./').lstrip('/');require(n not in ('.wh.app','.wh.licenses') and not (n.startswith('licenses/') and '.wh.' in n),'package whiteout drift')
     if n in expected:
      require(b.isfile() and n not in found,'duplicate/unsafe app/notice');data=f.extractfile(b).read();found[n]=sha(data)
      if n=='app':require(data[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',data,18)[0]=={'amd64':62,'arm64':183}[a] and b.mode&1,'app arch/mode mismatch')
      else:require(b.mode&4,'license unreadable')
 require(found==expected,'exact app/license bytes drift');return z

def planned(x,bases,revision,now):
 require(re.fullmatch('[0-9a-f]{40}',revision) and type(now) is int and max(b['published_at'] for b in bases.values())<now<min(b['expires_at'] for b in bases.values()),'revision/time drift');require(set(bases)==FILES,'wrong catalog variants');out={}
 for n,b in bases.items():
  d=copy.deepcopy(b);p=x['baseline_catalogs'][n];ids=[e['id'] for e in b['plugins']];require(len(ids)==len(set(ids))==100 and ids.count(ID)==1 and other99(b)==p['other_99_canonical_sha256'],'other99/order/count drift');i=ids.index(ID);e=copy.deepcopy(b['plugins'][i]);require(e==p['p014'] and e['version']=='1.0.2' and b['agent_sha256']==p['agent_sha256'] and b['release_tag']==OLD_TAG and b['version']=='1.6.13','exact prior P014/Agent drift');a='arm64' if 'arm64' in n else 'amd64';z=x['candidate']['images'][a];e.update(version='1.0.3',source_commit=SOURCE,installer_commit=revision,image_id=z['manifest_id' if '-containerd' in n else 'image_id'],image_archive_sha256=z['image_archive_sha256'],image_archive_size=z['image_archive_size']);require({k for k in set(e)|set(b['plugins'][i]) if e.get(k)!=b['plugins'][i].get(k)}<=ALLOWED,'P014 user runtime contract widened');d['plugins'][i]=e;d.update(release_tag=TAG,version='1.6.16',published_at=now);require([q['id'] for q in d['plugins']]==ids and d['plugins'][:i]==b['plugins'][:i] and d['plugins'][i+1:]==b['plugins'][i+1:] and d['agent_sha256']==b['agent_sha256'] and d['expires_at']==b['expires_at'],'other99 Agent or expiry changed');plugin_bundle._validate_catalog(d,'linux/'+a);out[n]=d
 return out
