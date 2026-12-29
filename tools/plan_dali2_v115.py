"""Exact single DALI replacement. Existing 97 entries/Agents remain unchanged; no signing or network."""
import copy,hashlib,io,json,tarfile,gzip
from pathlib import Path
import plugin_catalog
from build_connector_catalog import require,digest
ROOT=Path(__file__).resolve().parents[1];PACK=ROOT/'packaging/dali2-v115';LOCK=ROOT/'packaging/dali2-v115-lock.json'
def jb(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def lock():
 x=json.loads(LOCK.read_text());require(x['schema']=='tp819-dali2-single-replacement-v1' and x['only_replacement_id']=='dali2' and x['retained_entries']==97 and x['tag']=='plugin-connectors-v1.0.15' and x['catalog_version']=='1.6.11','wrong replacement scope');c=x['candidate'];require(c['id']=='dali2' and c['version']=='1.1.0' and c['source_commit']=='5ee1e89a75ae822bfa475956a005818464eb5ce7' and c['public_index']=='ghcr.io/thingspanel/thingspanel-plugin-dali2@sha256:c849018bd9b5ef31d695dc64b8fa83393534b6b719f5cadb0920745bfd96e00a','candidate identity drift');require(len(x['previous_release']['assets'])==206 and set(c['images'])=={'amd64','arm64'},'wrong asset scope');return x
def baselines(x,trust):
 rows={}
 for n,pin in x['baseline_catalogs'].items():
  p=PACK/n;require(digest(p)==pin['sha256'],'baseline bytes drift');d=plugin_catalog.load_verified(p,trust);require(d['release_tag']==x['previous_release']['tag'] and d['version']=='1.6.10' and len(d['plugins'])==98,'wrong signed baseline');rows[n]=d
 return rows
def archive(path,arch,x):
 pin=x['candidate']['images'][arch];require(digest(path)==pin['image_archive_sha256'] and path.stat().st_size==pin['image_archive_size'],'candidate archive bytes drift')
 with tarfile.open(path,'r:') as t:
  ms=t.getmembers();require(all(z.isfile() for z in ms) and len(ms)==len({z.name for z in ms}),'archive structure');files={z.name:t.extractfile(z).read() for z in ms}
 for n,b in files.items():
  require(n in ['index.json','manifest.json','oci-layout'] or n.startswith('blobs/sha256/'),'unexpected member');
  if n.startswith('blobs/sha256/'):require(hashlib.sha256(b).hexdigest()==n.split('/')[-1],'blob hash drift')
 desc,=json.loads(files['index.json'])['manifests'];require(desc['digest']==pin['manifest_id'],'manifest identity');m=json.loads(files['blobs/sha256/'+desc['digest'][7:]]);require(m['config']['digest']==pin['image_id'],'config identity');cfg=json.loads(files['blobs/sha256/'+pin['image_id'][7:]]);run=cfg['config'];require(cfg['architecture']==arch and cfg['os']=='linux' and run['User']=='10001:10001' and run['Entrypoint']==['/app'] and not any(run.get(k) for k in ['Labels','Volumes','OnBuild','Cmd']),'DALI exact safe runtime contract')
 docker,=json.loads(files['manifest.json']);require(docker=={'Config':'blobs/sha256/'+pin['image_id'][7:],'Layers':['blobs/sha256/'+d['digest'][7:] for d in m['layers']],'RepoTags':['ghcr.io/thingspanel/thingspanel-plugin-dali2:1.1.0']},'Docker/OCI reference mismatch');app=None
 for i,d in enumerate(m['layers']):
  b=files['blobs/sha256/'+d['digest'][7:]];require(len(b)==d['size'],'layer size');raw=gzip.decompress(b) if b.startswith(b'\x1f\x8b') else b;require('sha256:'+hashlib.sha256(raw).hexdigest()==cfg['rootfs']['diff_ids'][i],'layer diff ID mismatch')
  with tarfile.open(fileobj=io.BytesIO(raw)) as layer:
   for z in layer:
    if z.name.lstrip('./')=='app':require(z.isfile() and z.mode&0o005==0o005,'app not executable by agent UID65534');app=layer.extractfile(z).read()
 require(app is not None and hashlib.sha256(app).hexdigest()==pin['binary_sha256'],'exact binary drift');return pin
def planned(x,bases,revision,now):
 require(len(revision)==40,'exact installer revision required');result={}
 for n,b in bases.items():
  d=copy.deepcopy(b);d.update(release_tag=x['tag'],version=x['catalog_version'],published_at=now);a='arm64' if 'arm64' in n else 'amd64';p=x['candidate']['images'][a]
  e=next(z for z in d['plugins'] if z['id']=='dali2');require(e['version']=='1.0.0' and e['source_commit']=='432df3714ec7e8718b458be5a1629ce65c58633a','unexpected old DALI identity');e.update(version='1.1.0',source_commit=x['candidate']['source_commit'],installer_commit=revision,image_id=p['manifest_id' if '-containerd' in n else 'image_id'],image_archive_sha256=p['image_archive_sha256'],image_archive_size=p['image_archive_size'],display_name='DALI-2',description='通过 daliserver 采集灯具状态、亮度、组和场景；显式授权后支持开关、调光、场景及组控。');e['platform']['service_plugin']['name']='DALI-2';e['platform']['service_plugin']['description']=e['description']
  require([a['id'] for a in d['plugins']]==[a['id'] for a in b['plugins']],'entry order drift');require([a['id'] for a,z in zip(d['plugins'],b['plugins']) if a!=z]==['dali2'],'other entries changed');require(d['agent_sha256']==b['agent_sha256'] and d['expires_at']==b['expires_at'],'Agent or expiry drift');plugin_catalog.validate_catalog_bundle(d)
  for z in d['plugins']:plugin_catalog.check_entry(z)
  result[n]=d
 return result
