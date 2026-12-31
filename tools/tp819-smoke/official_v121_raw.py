"""Stock default on-demand original package only; no fixture CA or source access."""
import hashlib,json,os,pathlib,re,datetime,subprocess,sys,tempfile,time,urllib.request,urllib.parse
PIN=pathlib.Path(__file__).with_name('release_v121_p014_pins.json')
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
AGENT_SHA='baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
SUBNET='172.31.219.0/24'
def sha(p):
 h=hashlib.sha256()
 with pathlib.Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def canonical(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
STAGED_SHA={'catalog-linux-amd64-containerd.json': '78f6a571777328eb7f93ce66bbd31b214ef19a4cf868902b5d29cfe73edded7a', 'catalog-linux-amd64-containerd.json.sig': '2a585dc7f4de2d2a7efd74829376ad7f98e23016637f1699ea2c822700e2982e', 'catalog-linux-amd64.json': '8f9fd139ec5685871bb8e8423412022ab4fffe85b47437fe844a93661fd5ec37', 'catalog-linux-amd64.json.sig': '4d6bc22c97fe8a899cdca4eafc6a791754025e1e27e313702e1a107fb3f6cb90', 'catalog-linux-arm64-containerd.json': '165bbc11fe8b8c56483eed5720210f2b5da158538292b4514e7c125a9924833d', 'catalog-linux-arm64-containerd.json.sig': '848b3f6ebd91f2d4fcbd0c43105d87edcfda51205ad208b7e1e1f264007cd33d', 'catalog-linux-arm64.json': '106318e1021630a965ce8bb478a652917e7229d15027e06fc72a788b82d3e3fe', 'catalog-linux-arm64.json.sig': '540fe592d909399e1bc9747126a73f3e1a1a8692878f546fcc5450933736c299'}
ARCH_SHA={'amd64': '3556e1c56b1680b730cab506b4e1875311002559146b57b33e929e7d9cc21133', 'arm64': '2ee9f55c73bc35490df442ed0d66db6436440cd8b7d290b77b35214b7dff7f5f'}
VARIANT_SHA={'amd64-classic': 'b3cafc2db71125a82af715cdf0f6c6f654b43c1039df3af7b0f215570e539510', 'amd64-containerd': '3d023ae15289f17c4d476753ad5258435532f5e053cf6f12580fb0dea559c5bb', 'arm64-classic': '628baebe2391d4fab53be58eca24af96c8b955461e76b50435ea183eec29ccba', 'arm64-containerd': 'd72fa061a52ba2e12c01e761d33d04c647f1aa5c3f273cc138ccb62d6bb120c4'}
HEX40=re.compile('[0-9a-f]{40}')
HEX64=re.compile('[0-9a-f]{64}')
ROOT=pathlib.Path(__file__).resolve().parents[2]
REF='refs/heads/tp819/v121-p014-default-raw-smoke'
REPOSITORY='ThingsPanel/thingspanel-installer'
TEST_PATHS={'.github/workflows/tp819-v104-p001-official-smoke.yml','tools/tp819-smoke/official_v121_raw.py','tools/tp819-smoke/prepare_v121_raw.py','tools/tp819-smoke/release_v121_p014_pins.json','tools/tp819-smoke/test_official_v121_raw.py'}
PUBLIC_FIELDS=('public_release_id','public_release_target_commit','public_release_published_at','public_release_asset_count','public_catalog_asset_ids','public_original_archive_asset_ids','public_agent_asset_ids','public_live_files_sha256','public_readback_sha256','default_pages_commit','installer_main_commit_at_freeze')
def positive_ids(mapping,keys):
 assert isinstance(mapping,dict) and set(mapping)==set(keys)
 assert all(type(v) is int and v>0 for v in mapping.values()) and len(set(mapping.values()))==len(mapping)
 return set(mapping.values())
def pins(require_live=True):
 p=json.loads(PIN.read_text())
 assert (p['draft_release_id'],p['release_tag'],p['catalog_version'],p['catalog_entries'])==(504965385,'plugin-connectors-v1.0.21','1.6.17',100)
 assert p['signer_commit']=='d61b270074bdd99d451e8c245a2c80393eb565da'
 assert p['runtime_source']=='4d2fbdcc4ad363a0afea6e5fdf79ad53966362fe' and p['runtime_tree']=='fd6a05faceff4250bd5b1a748c8e2bbfe4c3d2c2'
 assert p['stock_root_sha256']==ROOT_SHA and p['test_cidr']=='192.0.2.240/32'
 assert p['candidate_index']=='sha256:66509dffa314e75823a3eb5fb8c27f5d61c0d9e8ae297f7807e317caafadd53f'
 assert canonical(p['verified_public_release_fields'])=='490dae272b7c6f8ea6948396ebecafd491a9fe17f56bd12ac0a5779a75bec637'
 assert p['planned_draft_archive_ids']=={'amd64':976227999,'arm64':976229209}
 assert p['staged_signed_files_sha256']==STAGED_SHA
 assert set(p['staged_signed_files_size'])==set(STAGED_SHA)
 for name,h in STAGED_SHA.items():
  f=ROOT/'plugins/connectors'/name
  assert sha(f)==h and f.stat().st_size==p['staged_signed_files_size'][name]
 assert set(p['architectures'])==set(ARCH_SHA) and all(canonical(p['architectures'][a])==h for a,h in ARCH_SHA.items())
 assert set(p['variants'])==set(VARIANT_SHA) and all(canonical(p['variants'][a])==h for a,h in VARIANT_SHA.items())
 for arch in ('amd64','arm64'):
  a=p['architectures'][arch]
  for variant in ('classic','containerd'):
   v=p['variants'][arch+'-'+variant];e=v['exact_signed_entry']
   assert (e['id'],e['version'],e['source_commit'],e['installer_commit'],e['delivery'])==('energy-data','1.0.4',p['runtime_source'],p['signer_commit'],'on-demand')
   assert e['image_id']==v['image_id']==a['config_image_id' if variant=='classic' else 'manifest_image_id']
   assert e['image_archive_sha256']==a['archive_sha256'] and e['image_archive_size']==a['archive_size']
   assert e['entrypoint']=='/app' and e['image_platform']=='linux/'+arch and e['health']=={'path':'/health','port':9001}
   assert set(e['env'])=={'CONNECTOR_SERVICE_IDENTIFIER=energy-data','CONNECTOR_INSTANCE_ID=energy-data-1','THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883','SERVICE_SYNC_INTERVAL=10s'}
   assert e['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'}
   assert set(e['env_user'])=={'ENERGY_DATA_ALLOWED_CIDRS'}
   f=e['env_user']['ENERGY_DATA_ALLOWED_CIDRS'];assert f['required'] is True and f['secret'] is False and 'default' not in f
 if p['state']=='HOLD_DEFAULT':
  assert not require_live and all(p[k] is None for k in PUBLIC_FIELDS if k!='installer_main_commit_at_freeze')
  assert p['installer_main_commit_at_freeze']=='53d0ee8c12299f06d19cd7a1336b921de108d1fa'
 else:
  assert p['state']=='PUBLIC_DEFAULT_VERIFIED' and all(p[k] is not None for k in PUBLIC_FIELDS)
  assert p['public_release_id']==504965385 and p['public_release_target_commit']==p['signer_commit'] and p['public_release_asset_count']==210
  assert datetime.datetime.fromisoformat(p['public_release_published_at'].replace('Z','+00:00')).tzinfo is not None
  assert HEX40.fullmatch(p['default_pages_commit']) and HEX40.fullmatch(p['installer_main_commit_at_freeze']) and HEX64.fullmatch(p['public_readback_sha256'])
  sets=[positive_ids(p['public_catalog_asset_ids'],STAGED_SHA),positive_ids(p['public_original_archive_asset_ids'],('amd64','arm64')),positive_ids(p['public_agent_asset_ids'],('amd64','arm64'))]
  assert sum(map(len,sets))==len(set.union(*sets)) and p['public_original_archive_asset_ids']==p['planned_draft_archive_ids']
  assert p['public_live_files_sha256']==STAGED_SHA
  assert all(p[k]==v for k,v in p['verified_public_release_fields'].items())
 return p
def source_boundary(parent,paths,p):
 assert parent==p['installer_main_commit_at_freeze'] and set(paths)==TEST_PATHS
def workflow_gate(p):
 assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_OS')=='Linux' and os.environ.get('RUNNER_ARCH')=='X64'
 assert os.environ.get('GITHUB_REPOSITORY')==REPOSITORY and os.environ.get('GITHUB_REF')==REF and os.environ.get('GITHUB_EVENT_NAME')=='workflow_dispatch'
 def git(*args):return subprocess.check_output(['git','-C',str(ROOT),*args],text=True).strip()
 head=git('rev-parse','HEAD');assert head==os.environ.get('GITHUB_SHA')
 parents=git('rev-list','--parents','-n','1','HEAD').split();assert len(parents)==2 and parents[0]==head
 source_boundary(parents[1],git('diff','--name-only','HEAD^','HEAD').splitlines(),p)
 assert git('status','--porcelain')==''
 print('PASS exact post-activation main parent and five test-only paths',parents[1],head,flush=True)
def variant_entry(p,variant):return p['variants']['amd64-'+variant]
def run(*args):return subprocess.check_output(args,stderr=subprocess.DEVNULL,timeout=90)
def inspect(kind,id):return json.loads(run('docker',kind,'inspect',id))[0]
def store():
 raw=run('docker','info','--format','{{json .Driver}}\n{{json .DriverStatus}}').decode().splitlines()
 assert len(raw)==2
 driver,status=map(json.loads,raw);assert isinstance(status,list) and all(isinstance(x,list) and len(x)==2 and all(isinstance(y,str) for y in x) for x in status)
 marker=['driver-type','io.containerd.snapshotter.v1'];types=[x for x in status if x[0]=='driver-type']
 if marker in status:assert types==[marker];return 'containerd'
 assert not types and driver in {'overlay2','overlay','btrfs','zfs','vfs','devicemapper','aufs'}
 return 'classic'
def clean(p):
 # Check both known forms; on either store a resolvable alternate identity is not a clean on-demand gate.
 for variant in ('classic','containerd'):
  image=variant_entry(p,variant)['image_id']
  r=subprocess.run(['docker','image','inspect',image],capture_output=True,text=True)
  assert r.returncode!=0 and 'No such image: '+image in r.stderr
def runtime():
 assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_OS')=='Linux' and os.environ.get('RUNNER_ARCH')=='X64' and os.getuid()==0
 project=os.environ['TP819_PROJECT'];assert re.fullmatch(r'tp819-ci-[0-9]+-[0-9]+',project)
 root=pathlib.Path.cwd().resolve();assert root==pathlib.Path(os.environ['RUNNER_TEMP'])/project/'stack'==pathlib.Path(os.environ['TP819_LAB_DIR']).resolve()
 assert os.environ.get('GITHUB_REPOSITORY')==REPOSITORY and os.environ.get('GITHUB_REF')==REF and os.environ.get('GITHUB_EVENT_NAME')=='workflow_dispatch'
 id=os.environ['TP819_RAW_ID'];assert id=='energy-data'
 return root,project,id,pins()
def activate(root,p):
 sys.path[:0]=[str(root/'config/native'),str(root/'tools')]
 import update,plugin_catalog
 variant=store();v=variant_entry(p,variant)
 name='catalog-linux-amd64'+('-containerd' if variant=='containerd' else '')+'.json'
 clean(p);assert update.active_plugin_directory(root) is None and update.pending_plugin_directory(root) is None
 m=update.prepare_optional_plugin(root,allow_download=True);assert m is not None
 bundle,trust,c,pending=m;assert pending and sha(trust)==ROOT_SHA
 assert sha(bundle/'plugins/plugin-catalog.json')==p['public_live_files_sha256'][name] and sha(bundle/'plugins/plugin-catalog.json.sig')==p['public_live_files_sha256'][name+'.sig']
 assert plugin_catalog.load_verified(bundle/'plugins/plugin-catalog.json',trust)==c
 assert (c['release_tag'],c['version'],c['target_platform'],c.get('image_store','classic'))==(p['release_tag'],p['catalog_version'],'linux/amd64',variant)
 assert len(c['plugins'])==len({e['id'] for e in c['plugins']})==100
 assert [e for e in c['plugins'] if e['id']=='energy-data']==[v['exact_signed_entry']]
 rest=sorted((e for e in c['plugins'] if e['id']!='energy-data'),key=lambda e:e['id']);assert len(rest)==99 and canonical(rest)==v['retained_entries_sha256']
 assert c['agent_sha256']==AGENT_SHA and sha(bundle/'bin/tp-agent')==AGENT_SHA
 update.preload_plugin_images(bundle,c);clean(p)
 assert update.activate_plugin_agent(root,None,m,False) and update.active_plugin_directory(root)==bundle and update.pending_plugin_directory(root) is None
 clean(p);print('PASS official default v121 exact signed catalog, stock Agent, on-demand image absent',flush=True)
 print('PASS selected actual Docker image store '+variant,flush=True)
def firewall(project,action):
 network=project+'_thingspanel_network'
 n=inspect('network',network);assert n['Name']==network and n['EnableIPv6'] is False and n['IPAM']['Config'][0]['Subnet']==SUBNET
 # Stock Agent downloads on the independent default bridge, not the target runtime subnet.
 a=inspect('container','tp-agent-'+project);assert set(a['NetworkSettings']['Networks'])=={'bridge'} and a['State']['Running']
 rule=['DOCKER-USER','-s',SUBNET,'!','-d',SUBNET,'-m','comment','--comment',project+'-v121-raw-only','-j','REJECT']
 if action=='add':
  assert subprocess.run(['iptables','-C',*rule],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0
  run('iptables','-I',*rule)
 run('iptables','-C',*rule)
 print('PASS scope-specific no-provider-egress firewall and independent Agent download network',flush=True)
def wait(fn,seconds=300):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  if v:=fn():return v
  time.sleep(3)
 raise AssertionError('bounded wait expired')
def install(project,id,p):
 from lab_api import init,api
 admin,tenant=init();entry,=[e for e in api('GET','/api/v1/plugin/catalog',admin) if e['id']==id]
 variant=store();v=variant_entry(p,variant);assert entry['version']=='1.0.4' and not entry.get('installation')
 fields=entry['fields'];assert set(fields)=={'ENERGY_DATA_ALLOWED_CIDRS'}
 assert fields['ENERGY_DATA_ALLOWED_CIDRS']['required'] is True and fields['ENERGY_DATA_ALLOWED_CIDRS']['secret'] is False and 'default' not in fields['ENERGY_DATA_ALLOWED_CIDRS']
 clean(p);public={'ENERGY_DATA_ALLOWED_CIDRS':p['test_cidr']};complete=public
 row=api('POST','/api/v1/plugin/installs',admin,{'plugin_id':id,'config':{}},headers={'Idempotency-Key':project+'-raw'})
 assert row['state']=='pending_config';iid=row['id'];clean(p)
 try:api('PUT','/api/v1/plugin/installs/'+iid+'/config',admin,{'config':{'ENERGY_DATA_ALLOWED_CIDRS':'0.0.0.0/0'}})
 except RuntimeError as exc:assert 'HTTP 400' in str(exc) or 'returned code 400' in str(exc)
 else:raise AssertionError('forbidden CIDR accepted')
 clean(p)
 print('PASS required missing configuration pending and on-demand image absent',flush=True)
 row=api('PUT','/api/v1/plugin/installs/'+iid+'/config',admin,{'config':complete});assert row['id']==iid
 ep='/api/v1/plugin/installs/'+iid
 def enabled():
  r=api('GET',ep,admin);assert r['state'] not in ('failed','disabled','error')
  return r if r['state']=='enabled' and r['health']=='ok' else None
 row=wait(enabled);assert row['plugin_id']==id and row['version']=='1.0.4' and row['config']==public and set(row.get('secrets_set') or [])==set()
 print('PASS actual enabled install exact configured public values and secret names only',flush=True)
 ledger=json.loads(run('docker','exec','tp-agent-'+project,'cat','/run/agent/state/state.json.activation'));rec=ledger['instances'][id];cid=rec['container_id']
 assert re.fullmatch('[0-9a-f]{64}',cid) and rec['started'] is True and rec['start_intent'] is True and rec.get('revoked') is False
 x=inspect('container',cid);h=x['HostConfig'];c=x['Config'];assert x['Image']==v['image_id'] and x['State']['Running'] and c['User']=='65534:65534' and c['Entrypoint']==['/app']
 desc=x.get('ImageManifestDescriptor')
 if variant=='containerd':assert isinstance(desc,dict) and desc.get('digest')==variant_entry(p,'containerd')['image_id']
 elif desc:assert desc.get('digest')==variant_entry(p,'containerd')['image_id']
 assert set(x['NetworkSettings']['Networks'])=={project+'_thingspanel_network'}
 assert run('docker','exec',cid,'id','-u').strip()==run('docker','exec',cid,'id','-g').strip()==b'65534'
 assert h['ReadonlyRootfs'] and 'ALL' in h['CapDrop'] and h['Privileged'] is False and not h.get('CapAdd') and any(s.startswith('no-new-privileges') for s in h['SecurityOpt'])
 env=dict(s.split('=',1) for s in c['Env'] if '=' in s);assert all(env[k]==vv for k,vv in public.items())
 assert all(env[k]==vv for k,vv in (s.split('=',1) for s in v['exact_signed_entry']['env']))
 assert 'SSL_CERT_FILE' not in env and 'SSL_CERT_DIR' not in env and not any(m.get('Destination','').startswith(('/app','/etc/ssl','/usr/local/share/ca-certificates')) for m in x.get('Mounts',[]))
 with tempfile.TemporaryDirectory() as d:
  dest=pathlib.Path(d);(dest/'licenses').mkdir()
  run('docker','cp',cid+':/app',str(dest/'app'));assert sha(dest/'app')==p['architectures']['amd64']['app_sha256']
  run('docker','cp',cid+':/licenses/.',str(dest/'licenses'))
  assert {str(f.relative_to(dest)):sha(f) for f in (dest/'licenses').rglob('*') if f.is_file()}==p['architectures']['amd64']['license_file_sha256']
 health=json.loads(run('docker','exec',cid,'wget','-qO-','http://127.0.0.1:9001/health'));assert health['status']=='ok' and health['serviceIdentifier']==id
 firewall(project,'check')
 plugin=api('GET','/api/v1/service/plugin/info',tenant,query={'service_identifier':id})
 assert api('GET','/api/v1/service/access/list',tenant,query={'service_plugin_id':plugin['id'],'page':1,'page_size':100})['list']==[]
 print('PASS actual on-demand exact image, app, notices, rootless runtime and health; no CA change, no binding',flush=True)
 # Independent archive verification after installation, no load or registry pull.
 url='https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+p['release_tag']+'/'+id+'-image-linux-amd64.tar'
 h=hashlib.sha256();n=0
 with urllib.request.urlopen(url,timeout=90) as r:
  assert r.status==200 and urllib.parse.urlsplit(r.url).hostname in ('github.com','release-assets.githubusercontent.com','objects.githubusercontent.com')
  for b in iter(lambda:r.read(1<<20),b''):n+=len(b);assert n<=p['architectures']['amd64']['archive_size'];h.update(b)
 assert n==p['architectures']['amd64']['archive_size'] and h.hexdigest()==p['architectures']['amd64']['archive_sha256']
 print('PASS independently downloaded exact public archive after actual install',flush=True)
 api('POST',ep+'/disable',admin,{})
 wait(lambda: (lambda r:r['desired']=='disabled' and r['state']=='installed')(api('GET',ep,admin)),90)
 def stopped():
  r=subprocess.run(['docker','container','inspect',cid],capture_output=True,text=True)
  if r.returncode!=0:return 'No such container: '+cid in r.stderr
  return json.loads(r.stdout)[0]['State']['Running'] is False
 wait(stopped,90)
 print('PASS normal disable, original raw package only; no physical/provider/control claim',flush=True)
if __name__=='__main__':
 mode=sys.argv[1]
 if mode=='check-pins':workflow_gate(pins());sys.exit(0)
 if mode=='check-hold-pins':pins(require_live=False);sys.exit(0)
 root,project,id,p=runtime()
 if mode=='activate':activate(root,p)
 elif mode=='firewall':firewall(project,'add')
 elif mode=='install':install(project,id,p)
 else:raise AssertionError('unknown mode')
