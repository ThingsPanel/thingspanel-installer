"""P001 1.1.1 actual stock DEFAULT Pages installation only, pinned public release.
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

HARNESS='8f596ccdf6421b1e1f2177a3c2556c50c3ac9707'
PACKAGE_SOURCE='00de0512b7ab19ca86ff6e1aec228653853c86d9'
RELEASE='plugin-connectors-v1.0.20'
IMAGE='sha256:2b75c4aa415e31dfc14585462644666034d27091ab042887e60f13d542bf55c7'
ARCHIVE_SHA='cccbed293ee18951c57c5be27bce5747aae4c9813eb045020eb1b06949d93e6f'
ARCHIVE_SIZE=6758400
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
AGENT_SHA='baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
CIDR='172.31.219.240/32'
ID='http-poll'
BASE='https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+RELEASE+'/'
PIN_PATH=pathlib.Path(__file__).with_name('pins.json')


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
    assert p['release_tag']==RELEASE and p['version']=='1.6.16'
    assert p['retained_entries_sha256']=='e21b04ecf79dfa6d27cc0f48715e9799fec29b34703a3b2a59989d8e557322de'
    assert p['agent_sha256']==AGENT_SHA
    assert p['catalog_sha256']=='5d18a2cb16ed8c0fbf5de51d8f6dddf6989d15032f543d77d2fa137b6cca04a0'
    assert p['sig_sha256']=='e6a6f9ca3aae4c73c86ec15077c996dcffa02da3c7581801474dd063f198bbcc'
    assert canonical(p['entry'])=='21c8a45f7707946e49ed990252d33a82f37f660d9a46b96cd402e4eadbeedc76'
    for k in ('catalog_sha256','sig_sha256','retained_entries_sha256'):
        assert re.fullmatch(r'[a-f0-9]{64}',p[k]) and int(p[k],16)!=0
    entry=p['entry']
    assert (entry['id'],entry['version'],entry['source_commit'],entry['delivery'])==(ID,'1.1.1',PACKAGE_SOURCE,'on-demand')
    assert (entry['image_id'],entry['image_platform'],entry['image_archive_sha256'],entry['image_archive_size'])==(IMAGE,'linux/amd64',ARCHIVE_SHA,ARCHIVE_SIZE)
    assert entry['entrypoint']=='/app' and entry['args']==[] and entry['health']=={'path':'/health','port':9001}
    assert entry['platform']['network_alias']==ID and entry['platform']['service_identifier']==ID
    assert entry['platform']['binding']=='none' and entry['platform']['http_port']==9001
    assert entry['platform']['service_plugin']['config']=={'sub_topic_prefix':'plugin/http-poll/','http_address':'{alias}:{http_port}'}
    assert entry['platform']['service_plugin']['service_type']==2
    assert entry['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'}
    assert set(entry['env'])=={'CONNECTOR_SERVICE_IDENTIFIER=http-poll','CONNECTOR_INSTANCE_ID=http-poll-1',
                               'THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883',
                               'SERVICE_SYNC_INTERVAL=10s'}
    field=entry['env_user']['HTTP_POLL_ALLOWED_CIDRS']
    assert set(entry['env_user'])=={'HTTP_POLL_ALLOWED_CIDRS'}
    assert field=={'description':'Operator-approved exact device/API destination CIDRs, comma separated; /0 forbidden. No shared management or cloud metadata networks. Required explicit value.',
                   'pattern':r'[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8])(?: *, *[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8]))*',
                   'required':True,'secret':False}
    assert re.fullmatch(r'[a-f0-9]{40}',entry['installer_commit'])
    return p


def runtime():
    assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_OS')=='Linux'
    assert os.environ.get('RUNNER_ARCH')=='X64' and os.getuid()==0
    assert os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_REPOSITORY')=='ThingsPanel/thingspanel-installer'
    project=os.environ['TP819_PROJECT']
    assert re.fullmatch(r'tp819-ci-[0-9]+-[0-9]+',project)
    root=pathlib.Path.cwd().resolve()
    assert root==pathlib.Path(os.environ['RUNNER_TEMP'])/project/'stack'
    assert root==pathlib.Path(os.environ['TP819_LAB_DIR']).resolve()
    return root,project,pinned(json.loads(PIN_PATH.read_text()))


def clean():
    info=json.loads(subprocess.check_output(['docker','info','--format','{{json .DriverStatus}}']))
    assert ['driver-type','io.containerd.snapshotter.v1'] not in (info or [])
    assert subprocess.run(['docker','image','inspect',IMAGE],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0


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
    assert len(c['plugins'])==len({e['id'] for e in c['plugins']})==100
    assert next(e for e in c['plugins'] if e['id']==ID)==pins['entry']
    retained=sorted((e for e in c['plugins'] if e['id']!=ID),key=lambda e:e['id'])
    assert len(retained)==99 and canonical(retained)==pins['retained_entries_sha256']
    assert c['agent_sha256']==AGENT_SHA and sha(bundle/'bin/tp-agent')==AGENT_SHA
    update.preload_plugin_images(bundle,c)
    clean()
    assert update.activate_plugin_agent(root,None,managed,False)
    assert update.active_plugin_directory(root)==bundle
    clean()
    print('PASS stock updater default Pages verified exact v120 signed catalog/signature/Agent; 100 entries, 99 others, on-demand image absent',flush=True)


def running(project,pins):
    ledger=json.loads(subprocess.check_output(['docker','exec','tp-agent-'+project,'cat','/run/agent/state/state.json.activation']))
    r=ledger['instances'][ID];cid=r['container_id']
    assert re.fullmatch(r'[0-9a-f]{64}',cid) and r['started'] and not r.get('revoked')
    x=json.loads(subprocess.check_output(['docker','inspect',cid]))[0];hc=x['HostConfig'];c=x['Config']
    assert x['Image']==IMAGE and x['State']['Running'] and c['User']=='65534:65534'
    assert hc['ReadonlyRootfs'] and 'ALL' in hc['CapDrop'] and not hc['Privileged'] and not hc.get('CapAdd') and hc['NetworkMode']!='host'
    assert c['Entrypoint']==['/app']
    assert any(v in ('no-new-privileges','no-new-privileges:true','no-new-privileges=true') for v in hc['SecurityOpt'])
    env=dict(v.split('=',1) for v in c['Env'] if '=' in v)
    assert all(env[k]==v for k,v in (s.split('=',1) for s in pins['entry']['env']))
    assert env['HTTP_POLL_ALLOWED_CIDRS']==CIDR
    assert not env.get('HTTP_POLL_MANAGED_CONTROL_TEST') and not env.get('HTTP_POLL_ALLOW_CONTROL_TEST')
    health=json.loads(subprocess.check_output(['docker','exec',cid,'wget','-qO-','http://127.0.0.1:9001/health']))
    assert health['status']=='ok' and health['serviceIdentifier']==ID
    print('PASS exact on-demand signed v1.1.1 image and production environment, UID/GID, read-only rootfs, caps, no privilege, explicit fixture CIDR, 10s, health and default managed control disabled',flush=True)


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
    root,project,pins=runtime()
    a=sys.argv[1]
    if a=='clean':clean()
    elif a=='activate':activate(root,pins)
    elif a=='running':running(project,pins)
    elif a=='archive':archive()
    else:raise ValueError(a)
