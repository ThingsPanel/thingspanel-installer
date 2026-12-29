"""P011 actual signed DEFAULT Pages only; no injected image, catalog URL or trust."""
import hashlib,json,os,pathlib,re,subprocess,sys,tempfile,urllib.request

SOURCE='b21aec942fcf79e230434d751dc51767570a8187'
RELEASE='plugin-connectors-v1.0.12';VERSION='1.6.8';ID='e3dc-rscp-local';OTHER='powerwall-local'
IMAGE='sha256:25d965dd0da7f95fd562dd21a1fb84624847dc744ad0ec5cc49b6683184a2f2b'
ARCHIVE_SHA='cd6bd425930a6bc04bd1d974a1e615f57ae1264be1e0e134d495927428520cac';ARCHIVE_SIZE=6604800
OTHER_IMAGE='sha256:84d4fd9abb14518c0d18d63bc1858b587f447d1db6698cd83aecd302e364e0c5'
OTHER_SOURCE='9dff33be6d744d6ab78c3ec65fb2dd0852f66c47';OTHER_ARCHIVE_SHA='7557e00aa912dd5bdd1a907015ec23b5a0095283295ebd26082fe10daa100787';OTHER_ARCHIVE_SIZE=6707200
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3';AGENT_SHA='baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
CIDR='172.31.219.240/32'; BASE='https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+RELEASE+'/'
PIN_PATH=pathlib.Path(__file__).with_name('release_v112_joint_pins.json')
PACKAGE_PATH=pathlib.Path(__file__).with_name('p011_package_receipt.json')
PACKAGE_SHA='1b3ce02d06b20b5b47802f914975c357ee2fd61c10433c516d5bd942f62bf522'

def sha(p):
 h=hashlib.sha256()
 with pathlib.Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def canonical(obj):return hashlib.sha256(json.dumps(obj,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def fixed_entry(e,id,source,image,archive,size):
 assert (e['id'],e['version'],e['source_commit'],e['delivery'])==(id,'1.0.0',source,'on-demand')
 assert (e['image_id'],e['image_platform'],e['image_archive_sha256'],e['image_archive_size'])==(image,'linux/amd64',archive,size)
 assert e['entrypoint']=='/app' and e['args']==[] and e['health']=={'path':'/health','port':9001}
 assert e['platform']['network_alias']==id and e['platform']['service_identifier']==id and e['platform']['binding']=='none' and e['platform']['http_port']==9001
 assert e['platform']['service_plugin']['config']=={'sub_topic_prefix':'plugin/'+id+'/','http_address':'{alias}:{http_port}'} and e['platform']['service_plugin']['service_type']==2
 assert e['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'}
 assert set(e['env'])=={'CONNECTOR_SERVICE_IDENTIFIER='+id,'CONNECTOR_INSTANCE_ID='+id+'-1','THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883','SERVICE_SYNC_INTERVAL=10s'}
 assert re.fullmatch(r'[a-f0-9]{40}',e['installer_commit']) and int(e['installer_commit'],16)!=0

def pinned(p):
 # A private signed artifact or prospective tag is NOT sufficient; root must
 # record actual public Pages/stock trust and the whole exact 97-entry catalog.
 assert p['state']=='PUBLIC_DEFAULT_VERIFIED'
 assert p['release_tag']==RELEASE and p['version']==VERSION and p['agent_sha256']==AGENT_SHA
 for k in ('catalog_sha256','sig_sha256','retained_entries_sha256'):
  assert re.fullmatch(r'[a-f0-9]{64}',p[k]) and int(p[k],16)!=0
 assert re.fullmatch(r'[a-f0-9]{40}',p['default_pages_commit']) and int(p['default_pages_commit'],16)!=0
 assert type(p['public_release_id']) is int and p['public_release_id']>0
 assert set(p['entries'])=={ID,OTHER}
 e=p['entries'][ID];fixed_entry(e,ID,SOURCE,IMAGE,ARCHIVE_SHA,ARCHIVE_SIZE)
 assert set(e['env_user'])=={'RSCP_ALLOWED_CIDRS'}
 f=e['env_user']['RSCP_ALLOWED_CIDRS'];assert f['required'] is True and f['secret'] is False and 'default' not in f and f.get('pattern')
 q=p['entries'][OTHER];fixed_entry(q,OTHER,OTHER_SOURCE,OTHER_IMAGE,OTHER_ARCHIVE_SHA,OTHER_ARCHIVE_SIZE)
 assert set(q['env_user'])=={'POWERWALL_ALLOWED_CIDRS','POWERWALL_GATEWAY_CA_B64'}
 for key,secret in (('POWERWALL_ALLOWED_CIDRS',False),('POWERWALL_GATEWAY_CA_B64',True)):
  v=q['env_user'][key];assert v['required'] is True and v['secret'] is secret and 'default' not in v and v.get('pattern')
 assert sha(PACKAGE_PATH)==PACKAGE_SHA
 expected=dict(json.loads(PACKAGE_PATH.read_text())['template']);expected.update(image_id=IMAGE,image_platform='linux/amd64')
 assert {k:e[k] for k in expected}==expected
 return p

def runtime():
 assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_OS')=='Linux' and os.environ.get('RUNNER_ARCH')=='X64' and os.getuid()==0
 project=os.environ['TP819_PROJECT'];assert re.fullmatch(r'tp819-ci-[0-9]+-[0-9]+',project)
 root=pathlib.Path.cwd().resolve();assert root==pathlib.Path(os.environ['RUNNER_TEMP'])/project/'stack' and root==pathlib.Path(os.environ['TP819_LAB_DIR']).resolve()
 return root,project,pinned(json.loads(PIN_PATH.read_text()))

def clean():
 info=json.loads(subprocess.check_output(['docker','info','--format','{{json .DriverStatus}}']));assert ['driver-type','io.containerd.snapshotter.v1'] not in (info or [])
 for target in (IMAGE,OTHER_IMAGE):
  r=subprocess.run(['docker','image','inspect',target],capture_output=True,text=True)
  assert r.returncode!=0 and ('No such image: '+target) in r.stderr,'not a proven absent image'

def activate(root,pins):
 sys.path[:0]=[str(root/'config/native'),str(root/'tools')]
 import update,plugin_catalog
 clean();assert update.active_plugin_directory(root) is None and update.pending_plugin_directory(root) is None
 managed=update.prepare_optional_plugin(root,allow_download=True) # exact original default source/trust
 assert managed is not None
 bundle,trust,c,pending=managed;assert pending and sha(trust)==ROOT_SHA
 assert sha(bundle/'plugins/plugin-catalog.json')==pins['catalog_sha256'] and sha(bundle/'plugins/plugin-catalog.json.sig')==pins['sig_sha256']
 assert plugin_catalog.load_verified(bundle/'plugins/plugin-catalog.json',trust)==c
 assert c['release_tag']==RELEASE and c['version']==VERSION and c['target_platform']=='linux/amd64' and c.get('image_store','classic')=='classic'
 assert len(c['plugins'])==len({e['id'] for e in c['plugins']})==97
 assert {e['id']:e for e in c['plugins'] if e['id'] in (ID,OTHER)}==pins['entries']
 retained=sorted((e for e in c['plugins'] if e['id'] not in (ID,OTHER)),key=lambda e:e['id']);assert len(retained)==95 and canonical(retained)==pins['retained_entries_sha256']
 assert c['agent_sha256']==AGENT_SHA and sha(bundle/'bin/tp-agent')==AGENT_SHA
 update.preload_plugin_images(bundle,c);clean()
 assert update.activate_plugin_agent(root,None,managed,False) and update.active_plugin_directory(root)==bundle
 clean()
 print('PASS stock updater default Pages exact v112 signed catalog/signature/Agent; 97 entries, 95 retained, both on-demand images absent',flush=True)

def running(project,pins):
 ledger=json.loads(subprocess.check_output(['docker','exec','tp-agent-'+project,'cat','/run/agent/state/state.json.activation']));r=ledger['instances'][ID];cid=r['container_id']
 assert re.fullmatch(r'[0-9a-f]{64}',cid) and r['started'] is True and r.get('revoked') is False
 x=json.loads(subprocess.check_output(['docker','inspect',cid]))[0];hc=x['HostConfig'];c=x['Config']
 assert x['Image']==IMAGE and x['State']['Running'] and c['User']=='65534:65534' and c['Entrypoint']==['/app']
 assert subprocess.check_output(['docker','exec',cid,'id','-u']).strip()==b'65534' and subprocess.check_output(['docker','exec',cid,'id','-g']).strip()==b'65534'
 assert hc['ReadonlyRootfs'] and 'ALL' in hc['CapDrop'] and hc['Privileged'] is False and not hc.get('CapAdd') and hc['NetworkMode']!='host'
 assert any(v in ('no-new-privileges','no-new-privileges:true','no-new-privileges=true') for v in hc['SecurityOpt'])
 env=dict(v.split('=',1) for v in c['Env'] if '=' in v);assert all(env[k]==v for k,v in (s.split('=',1) for s in pins['entries'][ID]['env']))
 assert env['RSCP_ALLOWED_CIDRS']==CIDR and 'SSL_CERT_FILE' not in env and 'SSL_CERT_DIR' not in env
 assert not any(m.get('Destination','').startswith(('/etc/ssl','/usr/local/share/ca-certificates','/app')) for m in x.get('Mounts',[]))
 assert sha(PACKAGE_PATH)==PACKAGE_SHA;pkg=json.loads(PACKAGE_PATH.read_text());assert pkg['source']==SOURCE and pkg['index_digest']=='sha256:7221c0042f616b7de673dec44e3e0b44bfa521e033906bbf28017697b8243b9f'
 a=pkg['architectures']['amd64'];assert a['config_digest']==IMAGE and a['archive_sha256']==ARCHIVE_SHA and a['archive_size']==ARCHIVE_SIZE
 with tempfile.TemporaryDirectory() as td:
  app=pathlib.Path(td)/'app';notices=pathlib.Path(td)/'licenses';notices.mkdir()
  subprocess.run(['docker','cp',cid+':/app',str(app)],check=True,stdout=subprocess.DEVNULL)
  assert sha(app)==a['app_sha256']=='f907cb2e8e40d4fc10514597ba2f6eb282414909f1ce4e9636fd086d276a2295'
  subprocess.run(['docker','cp',cid+':/licenses/.',str(notices)],check=True,stdout=subprocess.DEVNULL)
  observed={str(f.relative_to(notices)):'sha256:'+sha(f) for f in notices.rglob('*') if f.is_file()};assert observed==a['licenses'] and len(observed)==17
 print('PASS production image exact app and 17 notices; no connector image rebuild or trust override',flush=True)
 health=json.loads(subprocess.check_output(['docker','exec',cid,'wget','-qO-','http://127.0.0.1:9001/health']));assert health['status']=='ok' and health['serviceIdentifier']==ID
 print('PASS exact on-demand signed P011 1.0.0 image, environment, UID/GID, read-only rootfs, caps, no privilege, explicit fixture CIDR, 10s and health',flush=True)

def archive():
 h=hashlib.sha256();n=0
 # Independent public bytes AFTER on-demand install; do not load/call handoff URL into Agent.
 with urllib.request.urlopen(BASE+ID+'-image-linux-amd64.tar',timeout=90) as r:
  assert r.status==200 and r.url.startswith('https://')
  for b in iter(lambda:r.read(1<<20),b''):n+=len(b);assert n<=ARCHIVE_SIZE;h.update(b)
 assert n==ARCHIVE_SIZE and h.hexdigest()==ARCHIVE_SHA
 print('PASS exact public archive SHA256 '+ARCHIVE_SHA+' size '+str(n),flush=True)

if __name__=='__main__':
 if sys.argv[1]=='check-pins':pinned(json.loads(PIN_PATH.read_text()));sys.exit(0)
 root,project,pins=runtime();a=sys.argv[1]
 if a=='clean':clean()
 elif a=='activate':activate(root,pins)
 elif a=='running':running(project,pins)
 elif a=='archive':archive()
 else:raise ValueError(a)
