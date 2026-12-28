"""P045 1.0.4 actual stock DEFAULT Pages installation only, pinned public release.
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

HARNESS='518cc0735cc83e3d53ea6cb7e1e85fcd55f2176a'
PACKAGE_SOURCE='518cc0735cc83e3d53ea6cb7e1e85fcd55f2176a'
RELEASE='plugin-connectors-v1.0.10'
IMAGE='sha256:516108c882f4bd2e2ddb176871836a5ec2fcdd673220ed078327686ead6295ef'
ARCHIVE_SHA='a3979ac7d08d47b7e6e830602e01bcbca9e831b24c88dca422ed7c3b897b0036'
ARCHIVE_SIZE=6778880
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
AGENT_SHA='baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
CIDR='172.31.219.240/32'
ID='shelly-local'
PEER_ID='homematic-local'
PEER_SOURCE='a1ab86ebeb09bb52fa2e065ebaf937877c458489'
PEER_IMAGE='sha256:9ed8de5f732821172cd67545b536ec935bc93c3810b1cc25045a7ba0ac09166b'
PEER_ARCHIVE_SHA='07ca9f3ba06351c09dd2c7b9c6496a19cc98bd0bbc1a73734659faa66702cda5'
PEER_ARCHIVE_SIZE=6768640
BASELINE_RETAINED_93_SHA='92a554e624515b464f11eccb583457b31ca7dba79f5ee79dec94931ccae68c83'
BASE='https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+RELEASE+'/'
PIN_PATH=pathlib.Path(__file__).with_name('release_v110_p045_pins.json')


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
    assert p['release_tag']==RELEASE and p['version']=='1.6.6'
    assert p['agent_sha256']==AGENT_SHA
    for k in ('catalog_sha256','sig_sha256','retained_entries_sha256'):
        assert re.fullmatch(r'[a-f0-9]{64}',p[k]) and int(p[k],16)!=0
    assert re.fullmatch(r'[a-f0-9]{40}',p['default_pages_commit'])
    entry=p['entry']
    assert (entry['id'],entry['version'],entry['source_commit'],entry['delivery'])==(ID,'1.0.4',PACKAGE_SOURCE,'on-demand')
    assert (entry['image_id'],entry['image_platform'],entry['image_archive_sha256'],entry['image_archive_size'])==(IMAGE,'linux/amd64',ARCHIVE_SHA,ARCHIVE_SIZE)
    assert entry['entrypoint']=='/app' and entry['args']==[] and entry['health']=={'path':'/health','port':9001}
    assert entry['platform']['network_alias']==ID and entry['platform']['service_identifier']==ID
    assert entry['platform']['service_plugin']['config']['sub_topic_prefix']=='plugin/shelly-local/'
    assert entry['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'}
    assert set(entry['env'])=={'CONNECTOR_SERVICE_IDENTIFIER=shelly-local','CONNECTOR_INSTANCE_ID=shelly-local-1',
                               'THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883',
                               'SERVICE_SYNC_INTERVAL=10s'}
    field=entry['env_user']['SHELLY_ALLOWED_CIDRS']
    assert field['required'] is True and field['secret'] is False and not field.get('default') and field.get('pattern')
    assert re.fullmatch(r'[a-f0-9]{40}',entry['installer_commit'])
    peer=p['peer_entry']
    assert (peer['id'],peer['version'],peer['source_commit'],peer['delivery'])==(PEER_ID,'1.0.2',PEER_SOURCE,'on-demand')
    assert (peer['image_id'],peer['image_platform'],peer['image_archive_sha256'],peer['image_archive_size'])==(PEER_IMAGE,'linux/amd64',PEER_ARCHIVE_SHA,PEER_ARCHIVE_SIZE)
    assert peer['platform']['network_alias']==PEER_ID and peer['platform']['service_identifier']==PEER_ID and re.fullmatch(r'[a-f0-9]{40}',peer['installer_commit'])
    f=peer['env_user']['HOMEMATIC_ALLOWED_CIDRS'];assert f['required'] is True and f['secret'] is False and not f.get('default') and f.get('pattern')
    assert p['retained_v109_93_sha256']==BASELINE_RETAINED_93_SHA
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
    for image in (IMAGE,PEER_IMAGE):
        assert subprocess.run(['docker','image','inspect',image],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0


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
    assert next(e for e in c['plugins'] if e['id']==PEER_ID)==pins['peer_entry']
    retained93=sorted((e for e in c['plugins'] if e['id'] not in (ID,PEER_ID)),key=lambda e:e['id'])
    assert len(retained93)==93 and canonical(retained93)==BASELINE_RETAINED_93_SHA
    assert c['agent_sha256']==AGENT_SHA and sha(bundle/'bin/tp-agent')==AGENT_SHA
    update.preload_plugin_images(bundle,c)
    clean()
    assert update.activate_plugin_agent(root,None,managed,False)
    assert update.active_plugin_directory(root)==bundle
    clean()
    print('PASS stock updater default Pages verified exact v110 signed catalog/signature/Agent; 95 entries, 93 v109 retained, exact P019 peer, on-demand images absent',flush=True)


def running(project,pins):
    ledger=json.loads(subprocess.check_output(['docker','exec','tp-agent-'+project,'cat','/run/agent/state/state.json.activation']))
    r=ledger['instances'][ID];cid=r['container_id']
    assert re.fullmatch(r'[0-9a-f]{64}',cid) and r['started'] and not r.get('revoked')
    x=json.loads(subprocess.check_output(['docker','inspect',cid]))[0];hc=x['HostConfig'];c=x['Config']
    assert x['Image']==IMAGE and x['State']['Running'] and c['User']=='65534:65534'
    assert hc['ReadonlyRootfs'] and 'ALL' in hc['CapDrop'] and not hc['Privileged'] and hc['NetworkMode']!='host'
    assert any(v in ('no-new-privileges','no-new-privileges:true','no-new-privileges=true') for v in hc['SecurityOpt'])
    env=dict(v.split('=',1) for v in c['Env'] if '=' in v)
    assert all(env[k]==v for k,v in (s.split('=',1) for s in pins['entry']['env']))
    assert env['SHELLY_ALLOWED_CIDRS']==CIDR
    health=json.loads(subprocess.check_output(['docker','exec',cid,'wget','-qO-','http://127.0.0.1:9001/health']))
    assert health['status']=='ok' and health['serviceIdentifier']==ID
    print('PASS exact on-demand signed v1.0.4 image and production environment, UID/GID, read-only rootfs, caps, no privilege, explicit fixture CIDR, 10s and health',flush=True)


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
