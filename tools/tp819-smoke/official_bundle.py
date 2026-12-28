"""Read-only official signed P001 installation smoke helpers for disposable GitHub Linux.
No private signing material, no lab catalog, no GHCR image preloading.
"""
import hashlib,json,os,pathlib,subprocess,sys,urllib.request
ROOT=pathlib.Path.cwd()
sys.path.insert(0,str(ROOT/'config/native'));sys.path.insert(0,str(ROOT/'tools'))
import update,plugin_catalog,plugin_bundle
TAG='plugin-connectors-v1.0.4'
VERSION='1.6.0'
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
AGENT='baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
IMAGE='sha256:dffd4eaac1ee47b0268441d29ffd5a9dc06c5c2f48b1198c03fb18f57ae74463'
ARCHIVE='fece13964f2f0e0ec405f0029bc621c0dc2c078dfadeda77addc0a4548f12875'
SIZE=6707200
BASE='https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+TAG+'/'
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def clean():
    # No containerd variant claim: this exact runtime uses classic image store.
    info=json.loads(subprocess.check_output(['docker','info','--format','{{json .DriverStatus}}']))
    assert ['driver-type','io.containerd.snapshotter.v1'] not in (info or [])
    assert subprocess.run(['docker','image','inspect',IMAGE],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0,'P001 image unexpectedly preloaded'
def check(c):
    assert c['release_tag']==TAG and c['version']==VERSION and c['target_platform']=='linux/amd64' and c.get('image_store','classic')=='classic' and c['agent_sha256']==AGENT
    assert len(c['plugins'])==95 and len({x['id'] for x in c['plugins']})==95
    e=next(x for x in c['plugins'] if x['id']=='http-poll')
    assert e['version']=='1.0.1' and e['source_commit']=='3f4a5f419ca369aee60238ba561fdfd55ea7d662' and e['image_id']==IMAGE and e['image_archive_sha256']==ARCHIVE and e['image_archive_size']==SIZE and e['delivery']=='on-demand'
    return e
def download(url,path,limit):
    req=urllib.request.Request(url)
    with urllib.request.urlopen(req,timeout=90) as r,path.open('xb') as f:
        assert r.status==200 and r.url.startswith('https://')
        n=0
        for data in iter(lambda:r.read(65536),b''):
            n+=len(data);assert n<=limit;f.write(data)
def activate(mode,private):
    trust=private/'official-root.pem';trust.write_bytes(update.PLUGIN_TRUST_PEM)
    assert sha(trust)==ROOT_SHA
    clean()
    if mode=='release':
        # Official new public Release, before Pages changes. Exact official signature only.
        d=private/'release';d.mkdir()
        download(BASE+'catalog-linux-amd64.json',d/'catalog-linux-amd64.json',1<<20)
        download(BASE+'catalog-linux-amd64.json.sig',d/'catalog-linux-amd64.json.sig',1024)
        c=plugin_catalog.load_verified(d/'catalog-linux-amd64.json',trust);check(c)
        download(BASE+'tp-agent-linux-amd64',d/'tp-agent-linux-amd64',64<<20)
        assert sha(d/'tp-agent-linux-amd64')==AGENT
        (d/'tp-agent-linux-amd64').chmod(0o700)
        # The signed Agent itself downloads the on-demand archive; not pre-pulled or preloaded.
        assert update.start_plugin_agent(ROOT,trust,verified_catalog=c,bundle_root=_arrange_for_agent(d))
    elif mode=='pages':
        # Actual original updater prepares the signed bundle via its pinned helpers / official Pages.
        managed=update.prepare_optional_plugin(ROOT,allow_download=True,source='https://install.thingspanel.io')
        assert managed is not None
        bundle,approved_trust,c,pending=managed
        assert pending and sha(pathlib.Path(approved_trust))==ROOT_SHA
        check(c);assert sha(bundle/'bin/tp-agent')==AGENT
        update.preload_plugin_images(bundle,c);clean()
        assert update.activate_plugin_agent(ROOT,None,managed,False)
        assert update.active_plugin_directory(ROOT)==bundle
    else:raise ValueError('mode')
    clean()
def _arrange_for_agent(d):
    # Only signed release bytes (rename path, no content change) and stock helper.
    b=d/'bundle';(b/'bin').mkdir(parents=True);(b/'plugins').mkdir();(b/'tools').mkdir()
    import shutil
    shutil.copyfile(d/'tp-agent-linux-amd64',b/'bin/tp-agent');(b/'bin/tp-agent').chmod(0o700)
    for suffix in ('','.sig'):shutil.copyfile(d/('catalog-linux-amd64.json'+suffix),b/('plugins/plugin-catalog.json'+suffix))
    shutil.copyfile(ROOT/'tools/agent_host.py',b/'tools/agent_host.py')
    # stock agent_host.py imports these from its own directory.
    for p in (ROOT/'tools').glob('*.py'):
        target=b/'tools'/p.name
        if not target.exists():shutil.copyfile(p,target)
    return b
def archive():
    # Independent actual public Release archive byte check after installation;
    # no archive stored or imported by this helper.
    h=hashlib.sha256();n=0
    with urllib.request.urlopen(BASE+'http-poll-image-linux-amd64.tar',timeout=90) as r:
        assert r.status==200 and r.url.startswith('https://')
        for b in iter(lambda:r.read(1<<20),b''):
            n+=len(b);assert n<=SIZE;h.update(b)
    assert n==SIZE and h.hexdigest()==ARCHIVE
if __name__=='__main__':
    action=sys.argv[1]
    if action=='clean':clean()
    elif action=='activate':activate(sys.argv[2],pathlib.Path(sys.argv[3]))
    elif action=='archive':archive()
    else:raise ValueError(action)
