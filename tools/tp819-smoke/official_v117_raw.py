"""Stock default on-demand original package only; no fixture CA or source access."""
import hashlib,json,os,pathlib,re,secrets,subprocess,sys,tempfile,time,urllib.request,urllib.parse
PIN=pathlib.Path(__file__).with_name('release_v117_p079_pins.json')
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
AGENT_SHA='baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
SUBNET='172.31.219.0/24'
def sha(p):
 h=hashlib.sha256()
 with pathlib.Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def canonical(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def pins(require_live=True):
 p=json.loads(PIN.read_text())
 assert p['release_id']==502383656 and p['release_tag']=='plugin-connectors-v1.0.17' and p['catalog_version']=='1.6.13' and p['catalog_entries']==100
 if require_live:
  assert p['state']=='PUBLIC_DEFAULT_VERIFIED' and re.fullmatch('[0-9a-f]{40}',p['default_pages_commit']) and re.fullmatch('[0-9a-f]{40}',p['signer_commit'])
  assert set(p['live_files_sha256'])=={f'catalog-linux-{a}{store}.json{sig}' for a in ('amd64','arm64') for store in ('','-containerd') for sig in ('','.sig')}
  assert all(re.fullmatch('[0-9a-f]{64}',s) for s in p['live_files_sha256'].values())
 else:assert p['state'] in ('HOLD_DEFAULT','PUBLIC_DEFAULT_VERIFIED')
 assert set(p['variants'])=={'classic','containerd'}
 for name,v in p['variants'].items():
  e=v['candidate_entry']
  assert (e['id'],e['version'],e['source_commit'],e['delivery'],e['image_id'],e['image_archive_sha256'],e['image_archive_size'])==('nexblue-cloud','0.1.0','61c7906cd9604da32d4e8b18fbd48b6341976e91','on-demand',v['image_id'],p['archive_sha256'],p['archive_size'])
  assert 'installer_commit' not in e
  if require_live:assert v['exact_signed_entry']==dict(e,installer_commit=p['signer_commit'])
  assert e['entrypoint']=='/app' and e['image_platform']=='linux/amd64' and e['health']=={'path':'/health','port':9001}
  assert set(e['env'])=={'CONNECTOR_SERVICE_IDENTIFIER=nexblue-cloud','CONNECTOR_INSTANCE_ID=nexblue-cloud-1','THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883','SERVICE_SYNC_INTERVAL=10s'}
  assert e['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'}
  assert set(e['env_user'])=={'NEXBLUE_OWNER_USERNAME_SECRET','NEXBLUE_OWNER_PASSWORD','NEXBLUE_OWNER_SERIAL_SECRET','NEXBLUE_OWNER_REFERENCE_SECRET','NEXBLUE_OWNER_TENANT_ID','NEXBLUE_SELF_USE_CONFIRMED'}
  assert {k for k,f in e['env_user'].items() if f['secret']}=={'NEXBLUE_OWNER_USERNAME_SECRET','NEXBLUE_OWNER_PASSWORD','NEXBLUE_OWNER_SERIAL_SECRET','NEXBLUE_OWNER_REFERENCE_SECRET'} and all(f['required'] and 'default' not in f for f in e['env_user'].values())
  assert re.fullmatch('[0-9a-f]{64}',v['retained_entries_sha256'])
 assert p['variants']['classic']['image_id']=='sha256:b71abf69dbcf41a7223fe7a6b7e33f74464f5e7a7cee408511da1058aea278ab'
 assert p['variants']['containerd']['image_id']=='sha256:59b2ed79333a6c80070a9973f22751e9953297b3ed9a9570717a2429b723dbb0'
 assert p['archive_sha256']=='53b9a3528172f05bdbe75c79b00a408943715a799c0eb4d9806bd526da94b796' and p['archive_size']==6696960
 assert p['app_sha256']=='6e2c8cc0e54ead35670b61c5df58c9fda020243b487c4a64a83251a5c193ef03'
 assert len(p['license_file_sha256'])==14 and all(re.fullmatch('[0-9a-f]{64}',x) for x in p['license_file_sha256'].values())
 return p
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
 v=p['variants'][store()]
 r=subprocess.run(['docker','image','inspect',v['image_id']],capture_output=True,text=True)
 assert r.returncode!=0 and 'No such image: '+v['image_id'] in r.stderr
def runtime():
 assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_OS')=='Linux' and os.environ.get('RUNNER_ARCH')=='X64' and os.getuid()==0
 project=os.environ['TP819_PROJECT'];assert re.fullmatch(r'tp819-ci-[0-9]+-[0-9]+',project)
 root=pathlib.Path.cwd().resolve();assert root==pathlib.Path(os.environ['RUNNER_TEMP'])/project/'stack'==pathlib.Path(os.environ['TP819_LAB_DIR']).resolve()
 id=os.environ['TP819_RAW_ID'];assert id=='nexblue-cloud'
 return root,project,id,pins()
def activate(root,p):
 sys.path[:0]=[str(root/'config/native'),str(root/'tools')]
 import update,plugin_catalog
 variant=store();v=p['variants'][variant]
 name='catalog-linux-amd64'+('-containerd' if variant=='containerd' else '')+'.json'
 clean(p);assert update.active_plugin_directory(root) is None and update.pending_plugin_directory(root) is None
 m=update.prepare_optional_plugin(root,allow_download=True);assert m is not None
 bundle,trust,c,pending=m;assert pending and sha(trust)==ROOT_SHA
 assert sha(bundle/'plugins/plugin-catalog.json')==p['live_files_sha256'][name] and sha(bundle/'plugins/plugin-catalog.json.sig')==p['live_files_sha256'][name+'.sig']
 assert plugin_catalog.load_verified(bundle/'plugins/plugin-catalog.json',trust)==c
 assert (c['release_tag'],c['version'],c['target_platform'],c.get('image_store','classic'))==(p['release_tag'],p['catalog_version'],'linux/amd64',variant)
 assert len(c['plugins'])==len({e['id'] for e in c['plugins']})==100
 assert [e for e in c['plugins'] if e['id']=='nexblue-cloud']==[v['exact_signed_entry']]
 rest=sorted((e for e in c['plugins'] if e['id']!='nexblue-cloud'),key=lambda e:e['id']);assert len(rest)==99 and canonical(rest)==v['retained_entries_sha256']
 assert c['agent_sha256']==AGENT_SHA and sha(bundle/'bin/tp-agent')==AGENT_SHA
 update.preload_plugin_images(bundle,c);clean(p)
 assert update.activate_plugin_agent(root,None,m,False) and update.active_plugin_directory(root)==bundle and update.pending_plugin_directory(root) is None
 clean(p);print('PASS official default v117 exact signed catalog, stock Agent, on-demand image absent',flush=True)
 print('PASS selected actual Docker image store '+variant,flush=True)
def firewall(project,action):
 network=project+'_thingspanel_network'
 n=inspect('network',network);assert n['Name']==network and n['EnableIPv6'] is False and n['IPAM']['Config'][0]['Subnet']==SUBNET
 # Stock Agent downloads on the independent default bridge, not the target runtime subnet.
 a=inspect('container','tp-agent-'+project);assert set(a['NetworkSettings']['Networks'])=={'bridge'} and a['State']['Running']
 rule=['DOCKER-USER','-s',SUBNET,'!','-d',SUBNET,'-m','comment','--comment',project+'-v117-raw-only','-j','REJECT']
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
 from lab_api import init,api,credentials
 admin,tenant=init();entry,=[e for e in api('GET','/api/v1/plugin/catalog',admin) if e['id']==id]
 variant=store();v=p['variants'][variant];assert entry['version']=='0.1.0' and not entry.get('installation')
 fields=entry['fields'];assert all(f['required'] and 'default' not in f for f in fields.values())
 clean(p)
 email=credentials()['tenant']['email'];u,=[r for r in api('GET','/api/v1/user',admin,query={'email':email,'page':1,'page_size':10})['list'] if r['email']==email];assert u['authority']=='TENANT_ADMIN'
 secret={'NEXBLUE_OWNER_USERNAME_SECRET':'synthetic-'+secrets.token_hex(10)+'@example.invalid','NEXBLUE_OWNER_PASSWORD':'synthetic-'+secrets.token_hex(16),'NEXBLUE_OWNER_SERIAL_SECRET':'synthetic-'+secrets.token_hex(12),'NEXBLUE_OWNER_REFERENCE_SECRET':secrets.token_hex(32)}
 public={'NEXBLUE_OWNER_TENANT_ID':u['tenant_id'],'NEXBLUE_SELF_USE_CONFIRMED':'true'}
 assert set(fields)==set(secret)|set(public) and {k for k,f in fields.items() if f['secret']}==set(secret)
 partial=dict(public,**secret);missing='NEXBLUE_OWNER_PASSWORD';partial.pop(missing);complete={missing:secret[missing]}
 def redact(x):
  raw=json.dumps(x);assert all(s not in raw for s in secret.values())
 row=api('POST','/api/v1/plugin/installs',admin,{'plugin_id':id,'config':partial},headers={'Idempotency-Key':project+'-raw'})
 redact(row);assert row['state']=='pending_config';iid=row['id'];clean(p)
 assert missing not in (row.get('secrets_set') or [])
 print('PASS required missing configuration pending and on-demand image absent',flush=True)
 row=api('PUT','/api/v1/plugin/installs/'+iid+'/config',admin,{'config':complete});redact(row);assert row['id']==iid
 ep='/api/v1/plugin/installs/'+iid
 def enabled():
  r=api('GET',ep,admin);redact(r);assert r['state'] not in ('failed','disabled','error')
  return r if r['state']=='enabled' and r['health']=='ok' else None
 row=wait(enabled);assert row['plugin_id']==id and row['version']=='0.1.0' and row['config']==public and set(row.get('secrets_set') or [])==set(secret)
 redact(api('GET','/api/v1/plugin/catalog',admin))
 print('PASS actual enabled install exact configured public values and secret names only',flush=True)
 ledger=json.loads(run('docker','exec','tp-agent-'+project,'cat','/run/agent/state/state.json.activation'));rec=ledger['instances'][id];cid=rec['container_id']
 assert re.fullmatch('[0-9a-f]{64}',cid) and rec['started'] is True and rec['start_intent'] is True and rec.get('revoked') is False
 x=inspect('container',cid);h=x['HostConfig'];c=x['Config'];assert x['Image']==v['image_id'] and x['State']['Running'] and c['User']=='65534:65534' and c['Entrypoint']==['/app']
 desc=x.get('ImageManifestDescriptor')
 if variant=='containerd':assert isinstance(desc,dict) and desc.get('digest')==p['variants']['containerd']['image_id']
 elif desc:assert desc.get('digest')==p['variants']['containerd']['image_id']
 assert set(x['NetworkSettings']['Networks'])=={project+'_thingspanel_network'}
 assert run('docker','exec',cid,'id','-u').strip()==run('docker','exec',cid,'id','-g').strip()==b'65534'
 assert h['ReadonlyRootfs'] and 'ALL' in h['CapDrop'] and h['Privileged'] is False and not h.get('CapAdd') and any(s.startswith('no-new-privileges') for s in h['SecurityOpt'])
 env=dict(s.split('=',1) for s in c['Env'] if '=' in s);assert all(env[k]==vv for k,vv in dict(public,**secret).items())
 assert all(env[k]==vv for k,vv in (s.split('=',1) for s in v['exact_signed_entry']['env']))
 assert 'SSL_CERT_FILE' not in env and 'SSL_CERT_DIR' not in env and not any(m.get('Destination','').startswith(('/app','/etc/ssl','/usr/local/share/ca-certificates')) for m in x.get('Mounts',[]))
 with tempfile.TemporaryDirectory() as d:
  dest=pathlib.Path(d);(dest/'licenses').mkdir()
  run('docker','cp',cid+':/app',str(dest/'app'));assert sha(dest/'app')==p['app_sha256']
  run('docker','cp',cid+':/licenses/.',str(dest/'licenses'))
  assert {str(f.relative_to(dest)):sha(f) for f in (dest/'licenses').rglob('*') if f.is_file()}==p['license_file_sha256']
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
  for b in iter(lambda:r.read(1<<20),b''):n+=len(b);assert n<=p['archive_size'];h.update(b)
 assert n==p['archive_size'] and h.hexdigest()==p['archive_sha256']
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
 if mode=='check-pins':pins();sys.exit(0)
 if mode=='check-hold-pins':pins(require_live=False);sys.exit(0)
 root,project,id,p=runtime()
 if mode=='activate':activate(root,p)
 elif mode=='firewall':firewall(project,'add')
 elif mode=='install':install(project,id,p)
 else:raise AssertionError('unknown mode')
