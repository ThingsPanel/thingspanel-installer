"""P041 1.0.0 actual stock DEFAULT Pages installation only, pinned public release.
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

HARNESS='976550f125774836241118c436aae55b1ac1db43'
PACKAGE_SOURCE='9dff33be6d744d6ab78c3ec65fb2dd0852f66c47'
RELEASE='plugin-connectors-v1.0.12'
IMAGE='sha256:84d4fd9abb14518c0d18d63bc1858b587f447d1db6698cd83aecd302e364e0c5'
ARCHIVE_SHA='7557e00aa912dd5bdd1a907015ec23b5a0095283295ebd26082fe10daa100787'
ARCHIVE_SIZE=6707200
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
AGENT_SHA='baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
CIDR='172.31.219.240/32'
ID='powerwall-local'
OTHER='e3dc-rscp-local'
OTHER_IMAGE='sha256:25d965dd0da7f95fd562dd21a1fb84624847dc744ad0ec5cc49b6683184a2f2b'
OTHER_SOURCE='b21aec942fcf79e230434d751dc51767570a8187'
OTHER_ARCHIVE_SHA='cd6bd425930a6bc04bd1d974a1e615f57ae1264be1e0e134d495927428520cac'
OTHER_ARCHIVE_SIZE=6604800
BASE='https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+RELEASE+'/'
PIN_PATH=pathlib.Path(__file__).with_name('release_v112_joint_pins.json')


def sha(p):
    h=hashlib.sha256()
    with pathlib.Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()


def canonical(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def archive_handoff():
    path=pathlib.Path(__file__).with_name('p041_archive_handoff.json')
    assert sha(path)=='ebc5ca57183a54cd6ef268e54381f3aeca36cf8339be1987c03bf8671e140a86'
    data=json.loads(path.read_text())
    assert data['source_commit']==PACKAGE_SOURCE and data['id']==ID
    assert data['public_index'].endswith('@sha256:f6cddb719ca50a47632498d274d9bd4843caa8ceeb21f4a5cfce7b3fa94b25ab')
    return data

def pinned(p):
    # The actual publicly verified signed/default Pages bytes and complete
    # entry must be recorded separately after formal signed activation.
    assert p['state']=='PUBLIC_DEFAULT_VERIFIED'
    assert p['release_tag']==RELEASE and p['version']=='1.6.8'
    assert p['agent_sha256']==AGENT_SHA
    for k in ('catalog_sha256','sig_sha256','retained_entries_sha256'):
        assert re.fullmatch(r'[a-f0-9]{64}',p[k]) and int(p[k],16)!=0
    assert re.fullmatch(r'[a-f0-9]{40}',p['default_pages_commit']) and int(p['default_pages_commit'],16)!=0
    handoff=archive_handoff()
    assert type(p['public_release_id']) is int and p['public_release_id']>0
    assert set(p['entries'])=={ID,OTHER}
    entry=p['entries'][ID]
    q=p['entries'][OTHER]
    assert (q['id'],q['version'],q['source_commit'],q['delivery'])==(OTHER,'1.0.0',OTHER_SOURCE,'on-demand')
    assert (q['image_id'],q['image_platform'],q['image_archive_sha256'],q['image_archive_size'])==(OTHER_IMAGE,'linux/amd64',OTHER_ARCHIVE_SHA,OTHER_ARCHIVE_SIZE)
    assert q['entrypoint']=='/app' and q['args']==[] and q['health']=={'path':'/health','port':9001}
    assert q['platform']['network_alias']==OTHER and q['platform']['service_identifier']==OTHER and q['platform']['binding']=='none' and q['platform']['http_port']==9001
    assert q['platform']['service_plugin']['config']=={'sub_topic_prefix':'plugin/'+OTHER+'/','http_address':'{alias}:{http_port}'} and q['platform']['service_plugin']['service_type']==2
    assert q['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'}
    assert set(q['env'])=={'CONNECTOR_SERVICE_IDENTIFIER='+OTHER,'CONNECTOR_INSTANCE_ID='+OTHER+'-1','THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883','SERVICE_SYNC_INTERVAL=10s'}
    assert re.fullmatch(r'[a-f0-9]{40}',q['installer_commit']) and int(q['installer_commit'],16)!=0
    assert set(q['env_user'])=={'RSCP_ALLOWED_CIDRS'}
    f=q['env_user']['RSCP_ALLOWED_CIDRS'];assert f['required'] is True and f['secret'] is False and 'default' not in f and f.get('pattern')
    assert (entry['id'],entry['version'],entry['source_commit'],entry['delivery'])==(ID,'1.0.0',PACKAGE_SOURCE,'on-demand')
    assert (entry['image_id'],entry['image_platform'],entry['image_archive_sha256'],entry['image_archive_size'])==(IMAGE,'linux/amd64',ARCHIVE_SHA,ARCHIVE_SIZE)
    assert re.fullmatch(r'[a-f0-9]{40}',entry['installer_commit']) and int(entry['installer_commit'],16)!=0
    expected=dict(handoff['template'])
    expected.update(image_id=IMAGE,image_platform='linux/amd64')
    assert {k:entry[k] for k in expected}==expected
    assert set(entry['env_user'])=={'POWERWALL_ALLOWED_CIDRS','POWERWALL_GATEWAY_CA_B64'}
    for key,secret in [('POWERWALL_ALLOWED_CIDRS',False),('POWERWALL_GATEWAY_CA_B64',True)]:
        field=entry['env_user'][key]
        assert field['required'] is True and field['secret'] is secret and 'default' not in field and field.get('pattern')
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
    for target in (IMAGE,OTHER_IMAGE):
        result=subprocess.run(['docker','image','inspect',target],capture_output=True,text=True)
        assert result.returncode!=0 and ('No such image: '+target) in result.stderr, 'not a proven absent image'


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
    assert len(c['plugins'])==len({e['id'] for e in c['plugins']})==97
    assert {e['id']:e for e in c['plugins'] if e['id'] in (ID,OTHER)}==pins['entries']
    retained=sorted((e for e in c['plugins'] if e['id'] not in (ID,OTHER)),key=lambda e:e['id'])
    assert len(retained)==95 and canonical(retained)==pins['retained_entries_sha256']
    assert c['agent_sha256']==AGENT_SHA and sha(bundle/'bin/tp-agent')==AGENT_SHA
    update.preload_plugin_images(bundle,c)
    clean()
    assert update.activate_plugin_agent(root,None,managed,False)
    assert update.active_plugin_directory(root)==bundle
    clean()
    print('PASS stock updater default Pages verified exact v112 signed catalog/signature/Agent; 97 entries, 95 retained, both on-demand images absent',flush=True)


def running(project,pins):
    ledger=json.loads(subprocess.check_output(['docker','exec','tp-agent-'+project,'cat','/run/agent/state/state.json.activation']))
    r=ledger['instances'][ID];cid=r['container_id']
    assert re.fullmatch(r'[0-9a-f]{64}',cid) and r['started'] is True and r.get('revoked') is False
    x=json.loads(subprocess.check_output(['docker','inspect',cid]))[0];hc=x['HostConfig'];c=x['Config']
    assert x['Image']==IMAGE and x['State']['Running'] and c['User']=='65534:65534' and c['Entrypoint']==['/app']
    assert subprocess.check_output(['docker','exec',cid,'id','-u']).strip()==b'65534'
    assert subprocess.check_output(['docker','exec',cid,'id','-g']).strip()==b'65534'
    assert hc['ReadonlyRootfs'] and 'ALL' in hc['CapDrop'] and hc['Privileged'] is False and not hc.get('CapAdd') and hc['NetworkMode']!='host'
    assert any(v in ('no-new-privileges','no-new-privileges:true','no-new-privileges=true') for v in hc['SecurityOpt'])
    env=dict(v.split('=',1) for v in c['Env'] if '=' in v)
    assert all(env[k]==v for k,v in (s.split('=',1) for s in pins['entries'][ID]['env']))
    assert env['POWERWALL_ALLOWED_CIDRS']==CIDR
    ca=(pathlib.Path(os.environ['TP819_LAB_DIR']).parent/'private'/'operator-ca.b64').read_text()
    assert env['POWERWALL_GATEWAY_CA_B64']==ca and 0<len(ca)<=8192
    assert 'SSL_CERT_FILE' not in env and 'SSL_CERT_DIR' not in env
    assert not any(m.get('Destination','').startswith(('/etc/ssl','/usr/local/share/ca-certificates','/app')) for m in x.get('Mounts',[]))
    with tempfile.TemporaryDirectory() as td:
        app=pathlib.Path(td)/'app'
        subprocess.run(['docker','cp',cid+':/app',str(app)],check=True,stdout=subprocess.DEVNULL)
        assert sha(app)=='b589f4acfbace61a36e0340828781dc171106f9e781798410e8b8207415b5504'
        a=archive_handoff()['images']['amd64']
        assert a['image_id']==IMAGE
        notices=pathlib.Path(td)/'licenses';notices.mkdir()
        subprocess.run(['docker','cp',cid+':/licenses/.',str(notices)],check=True,stdout=subprocess.DEVNULL)
        observed={'licenses/'+str(f.relative_to(notices)):sha(f) for f in notices.rglob('*') if f.is_file()}
        assert observed==a['license_file_sha256'] and len(observed)==23
        subprocess.run(['docker','exec',cid,'test','!','-e','/usr/local/share/ca-certificates/tp819-fixture.crt'],check=True)
    print('PASS production image exact app bytes and 23 notices; no fixture CA mounts or system trust override (normal operator CA secret only)',flush=True)
    health=json.loads(subprocess.check_output(['docker','exec',cid,'wget','-qO-','http://127.0.0.1:9001/health']))
    assert health['status']=='ok' and health['serviceIdentifier']==ID
    print('PASS exact on-demand signed v1.0.0 image and production environment, UID/GID, read-only rootfs, caps, no privilege, explicit fixture CIDR, 10s and health',flush=True)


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
