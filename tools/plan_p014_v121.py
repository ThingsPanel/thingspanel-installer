"""Exact P014 v121 candidate plus final gate validation; no signing or network."""
import copy, gzip, hashlib, io, json, re, struct, tarfile
from pathlib import Path
import plugin_catalog, plugin_bundle
from build_connector_catalog import require, digest, image_metadata
ROOT=Path(__file__).resolve().parents[1]
PACK=ROOT/'packaging/p014-v121-production'; LOCK=ROOT/'packaging/p014-v121-lock.json'
BASE=ROOT/'plugins/connectors'; OLD_TAG='plugin-connectors-v1.0.20'; TAG='plugin-connectors-v1.0.21'; OLD_ID=504841408; OLD_TARGET='ed07e6f5d0ea10fbb190d4f1a69be7d9bfd949e2'
ID='energy-data'; SOURCE='4d2fbdcc4ad363a0afea6e5fdf79ad53966362fe'; TREE='fd6a05faceff4250bd5b1a748c8e2bbfe4c3d2c2'; INDEX='ghcr.io/thingspanel/thingspanel-connector-energy-data@sha256:66509dffa314e75823a3eb5fb8c27f5d61c0d9e8ae297f7807e317caafadd53f'
TRUST='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'; INITIAL='e355ee1939bd3a2baf25a87d3e238384e3ff32f4'; INITIAL_TREE='e082c2d04f4d5fb2cdfe02dc6b8aade63d33e285'
FILES={f'catalog-linux-{a}{s}.json' for a in ('amd64','arm64') for s in ('','-containerd')}; ARCHES=('amd64','arm64')
PINS={'amd64': ('afb539bbf4680bb366bbdd7b352108e5699ba87649c04b8b0cecf580c9f25fce', 6881280, 'sha256:6b657b9120399fd641740b288d02d532cd0e40c75c40ead2869e1e7326786b87', 'sha256:65f7d994c767e82becf726b70087ef6d27e5daf8aace3b6ce77ed924f4f04919', 'e5d5538e528c3c28ff10fb310785b34e22a1fce769695df0aa17b8e1258e1e1a'), 'arm64': ('a247faf014dfca6df461c26226773494694a72100e627b84caf64c829df0e0d6', 7127040, 'sha256:89bebbf6cbc889db696e2046c70f83ee1500a73d5b8f6f9526524ced85dca4ac', 'sha256:394c34f4b74034402f0dfb7ae7816e496825dfbd25c3e9787761732d585139d7', '4cfbab5559fb05f02b144dd6fa5dc1fcb624b8ad86718175736ef2faac13ef18')}
EVIDENCE={'archive-verification.json': '671b3c4ab64beaecefe1fe199a13ccb3f4c581285c817dbc1033ddda95c4eadd', 'package-artifacts.json': '4b768896be2ee9292105195e6b57b589fbc04080f6eafe1ec1b99b4dc047391a', 'package-evidence.json': '006e504183fa135d85988dcca805e320424c33ecadb773708672184c0af78c9b', 'package-run.json': '20ddf02d262168b4cb58606c6759452425ef3509189d76bab8d14627984278f4'}
BASELINE_SHA='4ef11f67478cd6fa93472a07e9e58962226250107895829a608e178fff57c35a'
FINAL_STOCK_SUMMARY_SHA='0ced3f1c361cddc62e12b4b6679d3484ebc838435087c18d6d187187800c8b1f' # independently verified four exact actual immutable stock lanes
FINAL_NAMES={'final-stock-summary.json','raw-stock-acceptance.txt','d025-stock-acceptance.txt','d035-stock-acceptance.txt','retained-stock-acceptance.txt'}
HOLD='HOLD_PENDING_ACTUAL_STOCK_RECEIPTS_AND_FINAL_ROOT_REVIEW_AND_EXACT_DRAFT_IDS'
ALLOWED={'version','source_commit','installer_commit','image_id','image_archive_sha256','image_archive_size'}
def plainsha(v):return isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) is not None
def posint(v):return type(v) is int and v>0
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(v):return sha(json.dumps(v,sort_keys=True,separators=(',',':')).encode())
def other99(v):return canon([e for e in v['plugins'] if e['id']!=ID])
def load(p):return json.loads(p.read_text())
def final_stock_summary(x):
 """All four actual accepted lanes are bound to this exact package."""
 require(x['status']=='FINAL_INDEPENDENT_REVIEW','HOLD: final stock evidence, draft IDs and root review absent')
 require(plainsha(FINAL_STOCK_SUMMARY_SHA) and isinstance(x['final_stock'],dict) and x['final_stock']=={'summary_sha256':FINAL_STOCK_SUMMARY_SHA} and x['evidence'].get('final-stock-summary.json')==FINAL_STOCK_SUMMARY_SHA,'final stock lock missing or root has not pinned exact final summary')
 s=load(PACK/'final-stock-summary.json')
 want={'candidate_index':INDEX.split('@')[1],'candidate_amd64_child':PINS['amd64'][3],'candidate_amd64_config':PINS['amd64'][2],'candidate_amd64_app_sha256':PINS['amd64'][4],'candidate_version':'1.0.4','source_commit':SOURCE,'source_tree':TREE}
 require(s['schema']=='tp819-p014-v121-exact-package-stock-gates-v1' and s['approved_candidate_inputs']==want and s['all_four_lanes_verified_official_artifact_digest'] is True,'final package identity or stock scope drift')
 lanes=s['lanes'];require(isinstance(lanes,list) and len(lanes)==4 and {z['lane'] for z in lanes}=={'raw','d025','d035','retained'},'exact four stock gates required')
 for z in lanes:
  require(z['status']=='success' and all(posint(z[k]) for k in ('attempt','run_id','job_id','artifact_id')) and re.fullmatch('[0-9a-f]{40}',z['head_sha']) and plainsha(z['artifact_zip_sha256']) and z['acceptance_sha256']==x['evidence'][z['lane']+'-stock-acceptance.txt'],'actual successful exact lane receipt absent')
 markers={
  'raw':('PASS actual running original image config and app bytes exactly match approved immutable candidate','PASS original exact candidate stock install and health'),
  'd025':('PASS D025 public current forecast and provenance','PASS D025 public history current value','PASS D025 public unbound discovery','PASS D025 public single source GET'),
  'd035':('PASS D035 GB-C access voucher and tenant persisted','PASS D035 GB-C single source GET','PASS D035 exact immutable package single-scope synthetic stock first-sequence acceptance GB-C'),
  'retained':('PASS D008 two synthetic contracts','PASS reviewed invalid license rejected','PASS reviewed DK1 unbound device discovery','PASS reviewed DK2 unbound device discovery','PASS reviewed DE-LU unbound device discovery','PASS exact combined 1.0.4 candidate existing Tempo/D012/D014 synthetic stock regression'),
 }
 for z in lanes:
  text=(PACK/(z['lane']+'-stock-acceptance.txt')).read_text()
  require(PINS['amd64'][2] in text and PINS['amd64'][4] in text and all(m in text for m in markers[z['lane']]) and not any(t.startswith('FAIL ') for t in text.splitlines()),'actual accepted exact app/config or lane markers missing: '+z['lane'])
 return s

def lock():
 x=candidate_lock();final_stock_summary(x)
 d=x['draft'];require(isinstance(d,dict) and posint(d['id']) and set(d['candidate_assets'])=={f'{ID}-image-linux-{a}.tar' for a in ARCHES},'exact reviewed draft asset IDs required')
 for a,z in x['candidate']['images'].items():
  b=d['candidate_assets'][z['release_asset']];require(posint(b['asset_id']) and b['sha256']==z['image_archive_sha256'] and b['size']==z['image_archive_size'],'candidate draft asset pin drift')
 require(len({z['asset_id'] for z in d['candidate_assets'].values()})==2,'distinct candidate asset IDs required')
 return x

def candidate_lock():
 x=load(LOCK)
 require(x['schema']=='tp819-p014-v121-reviewed-single-replacement-v1' and x['status'] in (HOLD,'FINAL_INDEPENDENT_REVIEW'),'wrong review scope/status')
 if x['status']==HOLD:require(x['draft'] is None and x['final_stock'] is None,'HOLD must contain no draft or final acceptance')
 base=ROOT/'packaging/p014-v121-baseline.json';require(digest(base)==BASELINE_SHA,'frozen exact previous release baseline drift');b=load(base);require(x['previous_release']==b['previous_release'] and x['baseline_catalogs']==b['baseline_catalogs'],'exact previous release/catalog pins drift')
 require(x['only_replacement_id']==ID and (x['old_version'],x['new_version'],x['tag'],x['catalog_version'])==('1.0.3','1.0.4',TAG,'1.6.17'),'wrong exact replacement')
 require((x['initial_main'],x['initial_tree'])==(INITIAL,INITIAL_TREE) and (x['retained_entries'],x['result_entries'],x['retained_inputs'],x['result_assets'])==(99,100,200,210) and x['make_latest'] is False and x['default_activation'] is False,'wrong hold scope')
 require(set(x['evidence'])==(set(EVIDENCE)|(FINAL_NAMES if x['status']=='FINAL_INDEPENDENT_REVIEW' else set())) and all(x['evidence'][n]==h for n,h in EVIDENCE.items()) and all(plainsha(h) and digest(PACK/n)==h for n,h in x['evidence'].items()),'immutable actual package/final gate evidence drift')
 q=load(PACK/'package-evidence.json');rec=load(PACK/'archive-verification.json');run=load(PACK/'package-run.json');arts=load(PACK/'package-artifacts.json')['artifacts']
 require(run['databaseId']==52907672169 and run['attempt']==1 and run['conclusion']=='success' and run['headSha']=='e79a3650f3a1d15131799e99bf676c38f249e370' and any(z['id']==18306271785 and z['digest']=='sha256:3f2d48c894f2aa06178ff3fd82a0f370450b5a9e33e9133268af5f7d9c526d91' for z in arts),'actual package build identity drift')
 require(q['image']==rec['public_index']==INDEX and q['source']==rec['source_commit']==SOURCE and q['tree']==rec['source_tree']==TREE,'candidate source evidence drift')
 c=x['candidate'];require((c['id'],c['version'],c['source_commit'],c['source_tree'],c['public_index'],c['package_run'],c['archive_preflight_sha256'])==(ID,'1.0.4',SOURCE,TREE,INDEX,52907672169,EVIDENCE['archive-verification.json']) and set(c['images'])==set(ARCHES),'candidate lock drift')
 for a,z in c['images'].items():
  require(tuple(z[k] for k in ('image_archive_sha256','image_archive_size','image_id','manifest_id','app_sha256'))==PINS[a] and z['release_asset']==f'{ID}-image-linux-{a}.tar' and all(rec['images'][a][k]==v for k,v in z.items()),'exact archive provenance drift')
  require(z['actual_user']=='65534:65534' and len(z['license_file_sha256'])==12,'UID/license scope drift')
 p=x['previous_release'];require((p['id'],p['tag'],p['target'])==(OLD_ID,OLD_TAG,OLD_TARGET) and len(p['assets'])==210 and set(x['baseline_catalogs'])==FILES,'wrong prior signed baseline')
 require(all(posint(z['asset_id']) and posint(z['size']) and plainsha(z['sha256']) for z in p['assets'].values()) and len({z['asset_id'] for z in p['assets'].values()})==210,'invalid prior asset pins')
 return x

def baselines(x,trust):
 require(digest(trust)==TRUST,'stock public trust root mismatch');out={}
 for n,p in x['baseline_catalogs'].items():
  f=BASE/n;s=BASE/(n+'.sig');a=x['previous_release']['assets'];require(digest(f)==p['catalog_sha256']==a[n]['sha256'] and digest(s)==p['signature_sha256']==a[n+'.sig']['sha256'],'signed baseline bytes drift')
  d=plugin_catalog.load_verified(f,trust);ids=[v['id'] for v in d['plugins']];require(d['release_tag']==OLD_TAG and d['version']=='1.6.16' and len(ids)==len(set(ids))==100 and ids.count(ID)==1 and other99(d)==p['other_99_canonical_sha256'] and d['plugins'][ids.index(ID)]==p['p014'] and d['agent_sha256']==p['agent_sha256'],'prior exact catalog scope drift')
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
  d=copy.deepcopy(b);p=x['baseline_catalogs'][n];ids=[e['id'] for e in b['plugins']];require(len(ids)==len(set(ids))==100 and ids.count(ID)==1 and other99(b)==p['other_99_canonical_sha256'],'other99/order/count drift');i=ids.index(ID);e=copy.deepcopy(b['plugins'][i]);require(e==p['p014'] and e['version']=='1.0.3' and b['agent_sha256']==p['agent_sha256'] and b['release_tag']==OLD_TAG and b['version']=='1.6.16','exact prior P014/Agent drift');a='arm64' if 'arm64' in n else 'amd64';z=x['candidate']['images'][a];e.update(version='1.0.4',source_commit=SOURCE,installer_commit=revision,image_id=z['manifest_id' if '-containerd' in n else 'image_id'],image_archive_sha256=z['image_archive_sha256'],image_archive_size=z['image_archive_size']);require({k for k in set(e)|set(b['plugins'][i]) if e.get(k)!=b['plugins'][i].get(k)}<=ALLOWED,'P014 user runtime contract widened');d['plugins'][i]=e;d.update(release_tag=TAG,version='1.6.17',published_at=now);require([q['id'] for q in d['plugins']]==ids and d['plugins'][:i]==b['plugins'][:i] and d['plugins'][i+1:]==b['plugins'][i+1:] and d['agent_sha256']==b['agent_sha256'] and d['expires_at']==b['expires_at'],'other99 Agent or expiry changed');plugin_bundle._validate_catalog(d,'linux/'+a);out[n]=d
 return out
