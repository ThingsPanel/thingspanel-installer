"""P059 1.0.2 actual stock DEFAULT Pages installation only, pinned public release.
No registry pull, local image/catalog, supplied trust root or alternate site.
"""
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.request
import tempfile

HARNESS='f55e757df64cf74f8017de36232f84b75f261657'
PACKAGE_SOURCE='18c2d192e26cdb070e47ba1cd362d2953326ecac'
RELEASE='plugin-connectors-v1.0.11'
IMAGE='sha256:28775139bee6ecef4b6d24f3857408384331b68ab83f90f0e7cff39351d6cea8'
ARCHIVE_SHA='1b96f062ea61c5be5df27a8a6375b32dac523b65a0c569c7f3ba27725d542652'
ARCHIVE_SIZE=6737920
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
AGENT_SHA='baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
CIDR='172.31.219.240/32'
ID='tinkerforge-warp-ws-local'
BASE='https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+RELEASE+'/'
PIN_PATH=pathlib.Path(__file__).with_name('release_v111_p059_pins.json')


def sha(p):
    h=hashlib.sha256()
    with pathlib.Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()


def canonical(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def pinned(p):
    # The actual publicly verified signed/default Pages bytes and complete
    # entry must be recorded separately after formal signed activation.
    assert p['state']=='PUBLIC_DEFAULT_VERIFIED'
    assert p['release_tag']==RELEASE and p['version']=='1.6.7'
    assert p['agent_sha256']==AGENT_SHA
    for k in ('catalog_sha256','sig_sha256','retained_entries_sha256'):
        assert re.fullmatch(r'[a-f0-9]{64}',p[k]) and int(p[k],16)!=0
    assert re.fullmatch(r'[a-f0-9]{40}',p['default_pages_commit']) and int(p['default_pages_commit'],16)!=0
    entry=p['entry']
    assert (entry['id'],entry['version'],entry['source_commit'],entry['delivery'])==(ID,'1.0.2',PACKAGE_SOURCE,'on-demand')
    assert (entry['image_id'],entry['image_platform'],entry['image_archive_sha256'],entry['image_archive_size'])==(IMAGE,'linux/amd64',ARCHIVE_SHA,ARCHIVE_SIZE)
    assert entry['entrypoint']=='/app' and entry['args']==[] and entry['health']=={'path':'/health','port':9001}
    assert entry['platform']['network_alias']==ID and entry['platform']['service_identifier']==ID
    assert entry['platform']['service_plugin']['config']=={'sub_topic_prefix':'plugin/tinkerforge-warp-ws-local/','http_address':'{alias}:{http_port}'}
    assert entry['platform']['service_plugin']['service_type']==2 and entry['platform']['binding']=='none' and entry['platform']['http_port']==9001
    assert entry['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'}
    assert set(entry['env'])=={'CONNECTOR_SERVICE_IDENTIFIER=tinkerforge-warp-ws-local','CONNECTOR_INSTANCE_ID=tinkerforge-warp-ws-local-1',
                               'THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883',
                               'SERVICE_SYNC_INTERVAL=10s'}
    assert set(entry['env_user'])=={'WARP_ALLOWED_CIDRS'}
    field=entry['env_user']['WARP_ALLOWED_CIDRS']
    assert field['required'] is True and field['secret'] is False and 'default' not in field and field.get('pattern')
    assert re.fullmatch(r'[a-f0-9]{40}',entry['installer_commit']) and int(entry['installer_commit'],16)!=0
    return p


def runtime():
    assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_OS')=='Linux'
    assert os.environ.get('RUNNER_ARCH')=='X64' and os.getuid()==0
    project=os.environ['TP819_PROJECT']
    assert re.fullmatch(r'tp819-ci-[0-9]+-[0-9]+',project)
    root=pathlib.Path.cwd().resolve()
    assert root==pathlib.Path(os.environ['RUNNER_TEMP'])/project/'stack'
    assert root==pathlib.Path(os.environ['TP819_LAB_DIR']).resolve()
    return root,project,pinned(json.loads(PIN_PATH.read_text()))


def clean():
    info=json.loads(subprocess.check_output(['docker','info','--format','{{json .DriverStatus}}']))
    assert ['driver-type','io.containerd.snapshotter.v1'] not in (info or [])
    result=subprocess.run(['docker','image','inspect',IMAGE],capture_output=True,text=True)
    assert result.returncode!=0 and ('No such image: '+IMAGE) in result.stderr, 'not a proven absent image'


def activate(root,pins):
    # Files and helper code are the unmodified pinned v1.4.10 updater.
    sys.path[:0]=[str(root/'config/native'),str(root/'tools')]
    import update,plugin_catalog
    clean()
    assert update.active_plugin_directory(root) is None and update.pending_plugin_directory(root) is None
    managed=update.prepare_optional_plugin(root,allow_download=True)  # DEFAULT source and original trust
    assert managed is not None
    bundle,trust,c,pending=managed
    assert pending and sha(trust)==ROOT_SHA
    assert sha(bundle/'plugins/plugin-catalog.json')==pins['catalog_sha256']
    assert sha(bundle/'plugins/plugin-catalog.json.sig')==pins['sig_sha256']
    assert plugin_catalog.load_verified(bundle/'plugins/plugin-catalog.json',trust)==c
    assert c['release_tag']==RELEASE and c['version']==pins['version'] and c['target_platform']=='linux/amd64' and c.get('image_store','classic')=='classic'
    assert len(c['plugins'])==len({e['id'] for e in c['plugins']})==95
    assert next(e for e in c['plugins'] if e['id']==ID)==pins['entry']
    retained=sorted((e for e in c['plugins'] if e['id']!=ID),key=lambda e:e['id'])
    assert len(retained)==94 and canonical(retained)==pins['retained_entries_sha256']
    assert c['agent_sha256']==AGENT_SHA and sha(bundle/'bin/tp-agent')==AGENT_SHA
    update.preload_plugin_images(bundle,c)
    clean()
    assert update.activate_plugin_agent(root,None,managed,False)
    assert update.active_plugin_directory(root)==bundle
    clean()
    print('PASS stock updater default Pages verified exact v111 signed catalog/signature/Agent; 95 entries, 94 retained, on-demand image absent',flush=True)


def running(project,pins):
    ledger=json.loads(subprocess.check_output(['docker','exec','tp-agent-'+project,'cat','/run/agent/state/state.json.activation']))
    r=ledger['instances'][ID];cid=r['container_id']
    assert re.fullmatch(r'[0-9a-f]{64}',cid) and r['started'] and not r.get('revoked')
    x=json.loads(subprocess.check_output(['docker','inspect',cid]))[0];hc=x['HostConfig'];c=x['Config']
    assert x['Image']==IMAGE and x['State']['Running'] and c['User']=='65534:65534'
    assert subprocess.check_output(['docker','exec',cid,'id','-u']).strip()==b'65534'
    assert subprocess.check_output(['docker','exec',cid,'id','-g']).strip()==b'65534'
    assert hc['ReadonlyRootfs'] and 'ALL' in hc['CapDrop'] and not hc['Privileged'] and hc['NetworkMode']!='host'
    assert any(v in ('no-new-privileges','no-new-privileges:true','no-new-privileges=true') for v in hc['SecurityOpt'])
    env=dict(v.split('=',1) for v in c['Env'] if '=' in v)
    assert all(env[k]==v for k,v in (s.split('=',1) for s in pins['entry']['env']))
    assert env['WARP_ALLOWED_CIDRS']==CIDR
    assert 'SSL_CERT_FILE' not in env and 'SSL_CERT_DIR' not in env
    assert not any(m.get('Destination','').startswith(('/etc/ssl','/usr/local/share/ca-certificates','/app')) for m in x.get('Mounts',[]))
    with tempfile.TemporaryDirectory() as td:
        app=pathlib.Path(td)/'app'
        subprocess.run(['docker','cp',cid+':/app',str(app)],check=True,stdout=subprocess.DEVNULL)
        assert sha(app)=='d50e79b739617939e55caa2f69aa27482907dacb56b0375cea4b08c9c203ee12'
        package=pathlib.Path(__file__).with_name('p059_package_receipt.json')
        assert sha(package)=='ca702504207fbf70ccd2e3409d758657647bc2710087adbe47722e2bb0273feb'
        pkg=json.loads(package.read_text());assert pkg['source']==PACKAGE_SOURCE and pkg['index_digest']=='sha256:d485f4f3e3083241f0a9d2382ee112cc34be171270e9fd07e1f38ad76bf11de3'
        a=next(x for x in pkg['platforms'] if x['platform']=='linux/amd64')
        assert a['config_digest']==IMAGE
        notices=pathlib.Path(td)/'licenses';notices.mkdir()
        subprocess.run(['docker','cp',cid+':/licenses/.',str(notices)],check=True,stdout=subprocess.DEVNULL)
        observed={str(f.relative_to(notices)):'sha256:'+sha(f) for f in notices.rglob('*') if f.is_file()}
        assert observed==a['licenses'] and len(observed)==19
        subprocess.run(['docker','exec',cid,'test','!','-e','/usr/local/share/ca-certificates/tp819-fixture.crt'],check=True)
    print('PASS production image exact app bytes and 19 notices; no fixture CA mounts or trust override',flush=True)
    health=json.loads(subprocess.check_output(['docker','exec',cid,'wget','-qO-','http://127.0.0.1:9001/health']))
    assert health['status']=='ok' and health['serviceIdentifier']==ID
    print('PASS exact on-demand signed v1.0.2 image and production environment, UID/GID, read-only rootfs, caps, no privilege, explicit fixture CIDR, 10s and health',flush=True)


def archive():
    # Independent public-byte evidence AFTER on-demand install, never loading it
    # into Docker or providing a caller URL to the stock Agent.
    h=hashlib.sha256();n=0
    with urllib.request.urlopen(BASE+ID+'-image-linux-amd64.tar',timeout=90) as r:
        assert r.status==200 and r.url.startswith('https://')
        for b in iter(lambda:r.read(1<<20),b''):
            n+=len(b);assert n<=ARCHIVE_SIZE;h.update(b)
    assert n==ARCHIVE_SIZE and h.hexdigest()==ARCHIVE_SHA
    print('PASS exact public archive SHA256 '+ARCHIVE_SHA+' size '+str(n),flush=True)


if __name__=='__main__':
    if sys.argv[1]=='check-pins':pinned(json.loads(PIN_PATH.read_text()));sys.exit(0)
    root,project,pins=runtime()
    a=sys.argv[1]
    if a=='clean':clean()
    elif a=='activate':activate(root,pins)
    elif a=='running':running(project,pins)
    elif a=='archive':archive()
    else:raise ValueError(a)
