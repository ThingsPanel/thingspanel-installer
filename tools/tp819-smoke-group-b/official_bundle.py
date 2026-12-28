"""Public Pages only, unchanged v1.4.10 trust and updater, clean classic image store."""
import hashlib,json,os,pathlib,subprocess,sys,urllib.request
ROOT=pathlib.Path.cwd()
sys.path.insert(0,str(ROOT/'config/native'));sys.path.insert(0,str(ROOT/'tools'))
import update
PIN=json.loads(pathlib.Path(__file__).with_name('pins.json').read_text())[os.environ['TP819_TASK']]
TAG='plugin-connectors-v1.0.4'; VERSION='1.6.0'
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
AGENT='baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
BASE='https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+TAG+'/'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def clean():
    info=json.loads(subprocess.check_output(['docker','info','--format','{{json .DriverStatus}}']))
    assert ['driver-type','io.containerd.snapshotter.v1'] not in (info or [])
    assert subprocess.run(['docker','image','inspect',PIN['image_id']],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0,'target image unexpectedly preloaded'
def activate():
    clean()
    managed=update.prepare_optional_plugin(ROOT,allow_download=True,source='https://install.thingspanel.io'); assert managed is not None
    bundle,trust,c,pending=managed
    assert pending and sha(pathlib.Path(trust))==ROOT_SHA
    assert c['release_tag']==TAG and c['version']==VERSION and c['target_platform']=='linux/amd64' and c.get('image_store','classic')=='classic' and c['agent_sha256']==AGENT
    assert len(c['plugins'])==95 and len({x['id'] for x in c['plugins']})==95
    e=next(x for x in c['plugins'] if x['id']==PIN['id'])
    for k in ('source_commit','image_id','image_archive_sha256','image_archive_size'): assert e[k]==PIN[k],k
    assert e['version']=='1.0.1' and e['delivery']=='on-demand'
    assert e['env_user'][PIN['cidr']]['required'] is True and not e['env_user'][PIN['cidr']].get('default')
    assert sha(bundle/'bin/tp-agent')==AGENT
    update.preload_plugin_images(bundle,c);clean()
    assert update.activate_plugin_agent(ROOT,None,managed,False)
    assert update.active_plugin_directory(ROOT)==bundle
    clean()
def archive():
    h=hashlib.sha256();n=0
    with urllib.request.urlopen(BASE+PIN['id']+'-image-linux-amd64.tar',timeout=90) as r:
        assert r.status==200 and r.url.startswith('https://')
        for b in iter(lambda:r.read(1<<20),b''):
            n+=len(b);assert n<=PIN['image_archive_size'];h.update(b)
    assert n==PIN['image_archive_size'] and h.hexdigest()==PIN['image_archive_sha256']
if __name__=='__main__': {'clean':clean,'activate':activate,'archive':archive}[sys.argv[1]]()
