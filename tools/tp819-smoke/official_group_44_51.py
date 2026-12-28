"""Official signed stock Pages only; no test signing, no registry preload."""
import hashlib,json,os,pathlib,subprocess,sys,urllib.request
ROOT=pathlib.Path.cwd()
sys.path.insert(0,str(ROOT/'config/native'));sys.path.insert(0,str(ROOT/'tools'))
import update,plugin_catalog
PINS=json.loads(pathlib.Path(__file__).with_name('pages_group_44_51.json').read_text())
TASK=os.environ['TP819_TASK']; P=PINS[TASK]; IMAGE=P['image_id']
TAG='plugin-connectors-v1.0.4'; VERSION='1.6.0'
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
AGENT='baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
BASE='https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+TAG+'/'
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def clean():
    info=json.loads(subprocess.check_output(['docker','info','--format','{{json .DriverStatus}}']))
    assert ['driver-type','io.containerd.snapshotter.v1'] not in (info or [])
    assert subprocess.run(['docker','image','inspect',IMAGE],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0,'target image unexpectedly preloaded'
def check(c):
    assert c['release_tag']==TAG and c['version']==VERSION and c['target_platform']=='linux/amd64' and c.get('image_store','classic')=='classic' and c['agent_sha256']==AGENT
    assert len(c['plugins'])==95 and len({x['id'] for x in c['plugins']})==95
    e=next(x for x in c['plugins'] if x['id']==P['id'])
    assert e['version']=='1.0.1' and e['source_commit']==P['source_commit'] and e['image_id']==IMAGE and e['image_archive_sha256']==P['archive_sha256'] and e['image_archive_size']==P['archive_size'] and e['delivery']=='on-demand'
    assert len(e['env_user'])==(2 if TASK=='P046' else 1)
    assert all(x['required'] and not x.get('secret') and not x.get('default') for x in e['env_user'].values())
    if TASK=='P046':
        assert 'SMA_SPEEDWIRE_INTERFACE' in e['env_user'] and 'SMA_SPEEDWIRE_ALLOWED_CIDRS' in e['env_user']
def activate():
    clean()
    managed=update.prepare_optional_plugin(ROOT,allow_download=True,source='https://install.thingspanel.io')
    assert managed is not None
    bundle,trust,c,pending=managed
    assert pending and sha(pathlib.Path(trust))==ROOT_SHA
    check(c); assert sha(bundle/'bin/tp-agent')==AGENT
    update.preload_plugin_images(bundle,c);clean()
    assert update.activate_plugin_agent(ROOT,None,managed,False)
    assert update.active_plugin_directory(ROOT)==bundle
    clean()
def catalog_api(ci):
    sys.path.insert(0,str(ci))
    from lab_api import init,api
    admin,_=init()
    rows=api('GET','/api/v1/plugin/catalog',admin)
    assert isinstance(rows,list)
    byid={}
    for x in rows:
        assert isinstance(x,dict) and isinstance(x.get('id'),str) and x['id'] not in byid
        byid[x['id']]=x
    assert byid.get('http-adapter',{}).get('version')=='1.2.1'
    assert byid.get('http-poll',{}).get('version')=='1.0.1'
    assert byid[P['id']]['version']=='1.0.1'
def runtime():
    ledger=json.loads(subprocess.check_output(['docker','exec','tp-agent-'+os.environ['TP819_PROJECT'],'cat','/run/agent/state/state.json.activation']))
    cid=ledger['instances'][P['id']]['container_id']
    x=json.loads(subprocess.check_output(['docker','inspect','--format','{{json .}}',cid]))
    hc=x['HostConfig']
    assert x['Image']==IMAGE and x['State']['Running'] and x['Config']['User']=='65534:65534'
    assert hc['ReadonlyRootfs'] and 'ALL' in hc['CapDrop'] and not hc['Privileged'] and hc['NetworkMode']!='host'
    assert any(v in ('no-new-privileges','no-new-privileges:true','no-new-privileges=true') for v in hc['SecurityOpt'])
def archive():
    h=hashlib.sha256();n=0
    with urllib.request.urlopen(BASE+P['id']+'-image-linux-amd64.tar',timeout=90) as r:
        assert r.status==200 and r.url.startswith('https://')
        for b in iter(lambda:r.read(1<<20),b''):
            n+=len(b);assert n<=P['archive_size'];h.update(b)
    assert n==P['archive_size'] and h.hexdigest()==P['archive_sha256']
if __name__=='__main__':
    action=sys.argv[1]
    if action=='clean':clean()
    elif action=='activate':activate()
    elif action=='catalog-api':catalog_api(pathlib.Path(sys.argv[2]))
    elif action=='runtime':runtime()
    elif action=='archive':archive()
    else:raise ValueError(action)
