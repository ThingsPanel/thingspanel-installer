"""Default Pages smoke helper, adapted from proven P001 stock updater path.
No private signing material, local catalog, GHCR pull or trust override.
"""
import hashlib,json,os,pathlib,subprocess,sys,urllib.request
ROOT=pathlib.Path.cwd()
sys.path.insert(0,str(ROOT/'config/native'));sys.path.insert(0,str(ROOT/'tools'))
import update
TASK=os.environ['TP819_FORMAL_TASK']
PINS=json.loads(pathlib.Path(__file__).with_name('tasks.json').read_text())[TASK]
TAG='plugin-connectors-v1.0.4'; VERSION='1.6.0'
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
AGENT='baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
IMAGE=PINS['catalog_image']; ARCHIVE=PINS['archive_hash']; SIZE=PINS['size']
PLUGIN=PINS['plugin_id']
BASE='https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+TAG+'/'
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def clean():
    info=json.loads(subprocess.check_output(['docker','info','--format','{{json .DriverStatus}}']))
    assert ['driver-type','io.containerd.snapshotter.v1'] not in (info or [])
    assert subprocess.run(['docker','image','inspect',IMAGE],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0,'exact target image unexpectedly preloaded'
def check(c):
    assert c['release_tag']==TAG and c['version']==VERSION and c['target_platform']=='linux/amd64' and c.get('image_store','classic')=='classic' and c['agent_sha256']==AGENT
    assert len(c['plugins'])==95 and len({x['id'] for x in c['plugins']})==95
    e=next(x for x in c['plugins'] if x['id']==PLUGIN)
    assert e['version']=='1.0.1' and e['source_commit']==PINS['source'] and e['image_id']==IMAGE and e['image_archive_sha256']==ARCHIVE and e['image_archive_size']==SIZE and e['delivery']=='on-demand'
def activate():
    # Exactly the original trust and default stock updater path proven by P001.
    assert hashlib.sha256(update.PLUGIN_TRUST_PEM).hexdigest()==ROOT_SHA
    clean()
    managed=update.prepare_optional_plugin(ROOT,allow_download=True,source='https://install.thingspanel.io')
    assert managed is not None
    bundle,approved_trust,c,pending=managed
    assert pending and sha(pathlib.Path(approved_trust))==ROOT_SHA
    check(c);assert sha(bundle/'bin/tp-agent')==AGENT
    update.preload_plugin_images(bundle,c);clean()
    assert update.activate_plugin_agent(ROOT,None,managed,False)
    assert update.active_plugin_directory(ROOT)==bundle
    clean()
def archive():
    h=hashlib.sha256();n=0
    with urllib.request.urlopen(BASE+PLUGIN+'-image-linux-amd64.tar',timeout=90) as r:
        assert r.status==200 and r.url.startswith('https://')
        for b in iter(lambda:r.read(1<<20),b''):
            n+=len(b);assert n<=SIZE;h.update(b)
    assert n==SIZE and h.hexdigest()==ARCHIVE
if __name__=='__main__':
    action=sys.argv[1]
    if action=='clean':clean()
    elif action=='activate':activate()
    elif action=='archive':archive()
    else:raise ValueError(action)
