"""Fetch anonymous immutable GHCR blobs and emit equivalent dual-format archives; no signing."""
import hashlib, json, pathlib, tarfile, urllib.request, urllib.parse, gzip, io, os
from concurrent.futures import ThreadPoolExecutor
root=pathlib.Path(__file__).resolve().parent
PINS={
'echonet-lite':('1.1.1','62c439193a0e7549d1be0f7bc3bd25a015064fa7','inputs/echonet-lite.json'),
'broadlink-local':('1.1.0','41f54b55367d80935f9fc971d56bf48d098f3e60','inputs/broadlink-local.json'),
'meross-local':('1.0.0','07e0d432145de1a292464c85021a10b8f20cd7ce','inputs/meross-local.json'),
'mysensors-mqtt':('1.1.0','c58c9c9c085ddb21fefb886454dd16b9034ff1be','inputs/mysensors-mqtt.json')}
def sha(b):return 'sha256:'+hashlib.sha256(b).hexdigest()
def j(b):return json.loads(b)
def compact(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def request(url,headers={}):
 with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=60) as r:
  return r.read(512*1024*1024+1)
def desc_get(repo,token,method,desc):
 b=request('https://ghcr.io/v2/'+repo+'/'+method+'/'+desc['digest'],
 {'Authorization':'Bearer '+token,'Accept':'application/vnd.oci.image.index.v1+json,application/vnd.docker.distribution.manifest.list.v2+json,application/vnd.oci.image.manifest.v1+json,application/vnd.docker.distribution.manifest.v2+json'})
 assert sha(b)==desc['digest'] and ('size' not in desc or len(b)==desc['size'])
 return b
def pack(item):
 name,(version,commit,path)=item
 expected=j((root/path).read_bytes())
 repo='thingspanel/thingspanel-connector-'+name
 token=j(request('https://ghcr.io/token?'+urllib.parse.urlencode({'service':'ghcr.io','scope':'repository:'+repo+':pull'})))['token']
 index=desc_get(repo,token,'manifests',{'digest':expected['index']})
 out=root/'registry'/name;out.mkdir(parents=True,exist_ok=True); (out/'index.json').write_bytes(index)
 source=root/'source'/name;source.mkdir(parents=True,exist_ok=True)
 for f in ('plugin-catalog-entry.example.json','device-connector.yaml'):
  b=request('https://raw.githubusercontent.com/ThingsPanel/thingspanel-connector-'+name+'/'+commit+'/'+f)
  (source/f).write_bytes(b)
 assert j((source/'plugin-catalog-entry.example.json').read_bytes())['version']==version
 result={'version':version,'source_commit':commit,'index':sha(index),'template_sha256':sha((source/'plugin-catalog-entry.example.json').read_bytes()),'architectures':{}}
 if 'catalog_commit' in expected:
  assert commit==expected['catalog_commit']
  result['source_commit']=expected['commit'];result['catalog_commit']=commit
 for arch in ('amd64','arm64'):
  d,=[x for x in j(index)['manifests'] if x.get('platform',{}).get('architecture')==arch and x['platform']['os']=='linux']
  assert d['digest']==expected['architectures'][arch]['manifest']
  raw=desc_get(repo,token,'manifests',d); m=j(raw)
  c=desc_get(repo,token,'blobs',m['config']);conf=j(c)
  assert sha(c)==expected['architectures'][arch]['config']
  assert conf['os']=='linux' and conf['architecture']==arch
  runtime=conf['config'];assert runtime['User']=='65534:65534' and runtime['Entrypoint']==['/app'] and not any(runtime.get(k) for k in ('Labels','Volumes','OnBuild','Cmd'))
  blob=lambda dg:'blobs/sha256/'+dg[7:]
  fs={blob(d['digest']):raw,blob(m['config']['digest']):c}
  diff_ids=[]
  for l in m['layers']:
   b=desc_get(repo,token,'blobs',l)
   assert l['mediaType'].endswith('.gzip') or l['mediaType'].endswith('+gzip')
   diff_ids.append(sha(gzip.decompress(b)));fs[blob(l['digest'])]=b
  assert diff_ids==conf['rootfs']['diff_ids']
  # Repository tag differs only in archive annotation; OCI child and config bytes untouched.
  tag=f'thingspanel/{name}-connector:{version}-{arch}'
  desc=dict(d);desc['annotations']={'io.containerd.image.name':'docker.io/'+tag,'org.opencontainers.image.ref.name':tag}
  fs['index.json']=compact({'schemaVersion':2,'manifests':[desc]})
  fs['oci-layout']=compact({'imageLayoutVersion':'1.0.0'})
  fs['manifest.json']=compact([{'Config':blob(m['config']['digest']),'Layers':[blob(l['digest']) for l in m['layers']],'RepoTags':[tag]}])
  archives=root/'archives';archives.mkdir(exist_ok=True)
  dest=archives/f'{name}-image-linux-{arch}.tar'
  with tarfile.open(dest,'w') as t:
   for path,b in sorted(fs.items()):
    ti=tarfile.TarInfo(path);ti.size=len(b);ti.mtime=0;ti.mode=0o644;t.addfile(ti,io.BytesIO(b))
  result['architectures'][arch]={'manifest_id':sha(raw),'image_id':sha(c),'image_archive_size':dest.stat().st_size,'image_archive_sha256':sha(dest.read_bytes())[7:],'layers_verified':len(m['layers']),'diff_ids_verified':True}
  (out/f'{arch}-manifest.json').write_bytes(raw);(out/f'{arch}-config.json').write_bytes(c)
  print(name,arch,'validated',dest.stat().st_size,flush=True)
 return name,result
if __name__=='__main__':
 import argparse
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--only',choices=tuple(PINS));args=parser.parse_args()
 selected={k:v for k,v in PINS.items() if args.only is None or k==args.only}
 with ThreadPoolExecutor(max_workers=3) as x: results=dict(x.map(pack,selected.items()))
 expected=j((root/'expected-lock.json').read_bytes())
 assert results=={k:expected[k] for k in selected}, 'archive reconstruction differs from checked-in lock'
 if args.only is None: (root/'locked-images.json').write_text(json.dumps(results,indent=2)+'\n')
