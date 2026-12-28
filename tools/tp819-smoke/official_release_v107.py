"""Actual public signed release only: no registry pull, lab key, or Pages."""
import hashlib,json,os,pathlib,subprocess,sys,urllib.request
ROOT=pathlib.Path.cwd()
sys.path[:0]=[str(ROOT/'config/native'),str(ROOT/'tools')]
import update,plugin_catalog
PINS=json.loads(pathlib.Path(__file__).with_name('release_v107_pins.json').read_text())
TASK=os.environ['TP819_TASK']; P=PINS['entries'][TASK]
IMAGE=P['image_id']; ID=P['id']
BASE='https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+PINS['release_tag']+'/'
ROOT_SHA='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def clean():
    info=json.loads(subprocess.check_output(['docker','info','--format','{{json .DriverStatus}}']))
    assert ['driver-type','io.containerd.snapshotter.v1'] not in (info or [])
    assert subprocess.run(['docker','image','inspect',IMAGE],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0
def download(name,path,limit):
    req=urllib.request.Request(BASE+name)
    with urllib.request.urlopen(req,timeout=90) as r,path.open('xb') as f:
        assert r.status==200 and r.url.startswith('https://')
        n=0
        for b in iter(lambda:r.read(1<<20),b''):
            n+=len(b);assert n<=limit;f.write(b)
def activate(private):
    assert PINS['catalog_sha256'] and PINS['sig_sha256'], 'HOLD exact published signature pins missing'
    if os.environ['TP819_SMOKE_MODE']=='pages':
        clean()
        managed=update.prepare_optional_plugin(ROOT,allow_download=True)
        assert managed is not None
        bundle,trust,c,pending=managed
        assert pending and sha(pathlib.Path(trust))==ROOT_SHA
        assert sha(bundle/'plugins/plugin-catalog.json')==PINS['catalog_sha256']
        assert sha(bundle/'plugins/plugin-catalog.json.sig')==PINS['sig_sha256']
        assert plugin_catalog.load_verified(bundle/'plugins/plugin-catalog.json',trust)==c
        assert c['release_tag']==PINS['release_tag'] and c['version']==PINS['version'] and len(c['plugins'])==95 and c['target_platform']=='linux/amd64' and c.get('image_store','classic')=='classic'
        assert c['agent_sha256']==PINS['agent_sha256'] and sha(bundle/'bin/tp-agent')==PINS['agent_sha256']
        e=next(e for e in c['plugins'] if e['id']==ID); assert e==P
        update.preload_plugin_images(bundle,c);clean()
        assert update.activate_plugin_agent(ROOT,None,managed,False) and update.active_plugin_directory(ROOT)==bundle
        clean();print('PASS exact v107 public signed catalog/signature/Agent hashes; image absent',flush=True)
        return
    assert os.environ['TP819_SMOKE_MODE']=='release'
    import shutil
    clean()
    trust=private/'official-root.pem';trust.write_bytes(update.PLUGIN_TRUST_PEM)
    assert sha(trust)==ROOT_SHA
    d=private/'release';d.mkdir()
    name='catalog-linux-amd64.json'
    download(name,d/name,1<<20);download(name+'.sig',d/(name+'.sig'),1024)
    assert sha(d/name)==PINS['catalog_sha256'] and sha(d/(name+'.sig'))==PINS['sig_sha256']
    c=plugin_catalog.load_verified(d/name,trust)
    assert c['release_tag']==PINS['release_tag'] and c['version']==PINS['version'] and c['target_platform']=='linux/amd64' and c.get('image_store','classic')=='classic'
    assert c['agent_sha256']==PINS['agent_sha256'] and len(c['plugins'])==len({e['id'] for e in c['plugins']})==95
    assert all(next(e for e in c['plugins'] if e['id']==p['id'])==p for p in PINS['entries'].values())
    download('tp-agent-linux-amd64',d/'tp-agent-linux-amd64',64<<20)
    assert sha(d/'tp-agent-linux-amd64')==PINS['agent_sha256']
    b=d/'bundle';(b/'bin').mkdir(parents=True);(b/'plugins').mkdir();(b/'tools').mkdir()
    shutil.copyfile(d/'tp-agent-linux-amd64',b/'bin/tp-agent');(b/'bin/tp-agent').chmod(0o700)
    for suffix in ('','.sig'):shutil.copyfile(d/(name+suffix),b/('plugins/plugin-catalog.json'+suffix))
    for p in (ROOT/'tools').glob('*.py'):shutil.copyfile(p,b/'tools'/p.name)
    assert update.start_plugin_agent(ROOT,trust,verified_catalog=c,bundle_root=b)
    clean()
    print('PASS exact v107 public signed catalog/signature/Agent hashes; image absent',flush=True)
def archive():
    h=hashlib.sha256();n=0
    with urllib.request.urlopen(BASE+ID+'-image-linux-amd64.tar',timeout=90) as r:
        assert r.status==200 and r.url.startswith('https://')
        for b in iter(lambda:r.read(1<<20),b''):
            n+=len(b);assert n<=P['image_archive_size'];h.update(b)
    assert n==P['image_archive_size'] and h.hexdigest()==P['image_archive_sha256']
    print('PASS exact public archive SHA256 '+P['image_archive_sha256']+' size '+str(n),flush=True)
def install(ci):
    import time,re
    sys.path.insert(0,str(ci));from lab_api import init,api
    admin,_=init()
    rows=api('GET','/api/v1/plugin/catalog',admin)
    assert len(rows)==len({r['id'] for r in rows}) and isinstance(rows,list)
    byid={r['id']:r for r in rows}
    assert byid['http-adapter']['version']=='1.2.1' and byid['http-poll']['version']=='1.0.1'
    assert all(byid[p['id']]['version']=='1.0.2' for p in PINS['entries'].values())
    assert all(byid[n]['version']=='1.0.2' for n in ('fritz-aha-local','shelly-local','sonoff-local'))
    entry=byid[ID];assert not entry.get('installation')
    cidr=next(k for k in P['env_user'] if k.endswith('_ALLOWED_CIDRS'))
    for k,v in P['env_user'].items():
        x=entry['fields'][k]
        assert x.get('required')==v['required'] and x.get('secret')==v['secret']
        assert x.get('default')==v.get('default') or (not x.get('default') and not v.get('default'))
    print('PASS stock catalog preserves baseline and P044 and three existing v1.0.2 entries and operator fields',flush=True)
    row=api('POST','/api/v1/plugin/installs',admin,{'plugin_id':ID,'config':{}},headers={'Idempotency-Key':'tp819-v107-'+TASK})
    assert row['state']=='pending_config' and row.get('id') and row.get('generation',0)==0
    clean()
    print('PASS missing CIDR pending_config image still absent',flush=True)
    path='/api/v1/plugin/installs/'+row['id']
    for forbidden in ('0.0.0.0/0','::/0','not-cidr','192.0.2.240/32,0.0.0.0/0'):
        try:api('PUT',path+'/config',admin,{'config':{cidr:forbidden}})
        except RuntimeError as exc:assert 'HTTP 400' in str(exc) or 'returned code 400' in str(exc)
        else:raise AssertionError('invalid CIDR accepted')
        assert api('GET',path,admin)['state']=='pending_config'
    clean()
    print('PASS forbidden CIDRs denied before start; signed plugin still absent',flush=True)
    # TEST-NET destination only, no simulator/device traffic, no binding, no command.
    row=api('PUT',path+'/config',admin,{'config':{cidr:'192.0.2.240/32'}})
    assert row['state'] in ('installing','enabled') and row.get('config',{}).get(cidr)=='192.0.2.240/32'
    for _ in range(60):
        row=api('GET',path,admin)
        view={k:row.get(k) for k in ('plugin_id','state','desired','health','version','generation','op_step','error_code')}
        assert all(v is None or isinstance(v,int) or isinstance(v,str) and re.fullmatch(r'[a-zA-Z0-9._:-]{0,80}',v) for v in view.values())
        print('SAFE INSTALL '+json.dumps(view),flush=True)
        if row['state']=='enabled':break
        assert row['state'] not in ('failed','disabled','error');time.sleep(5)
    else:raise AssertionError('activation deadline')
    assert row['version']=='1.0.2' and row.get('config',{}).get(cidr)=='192.0.2.240/32'
    for k in P['env_user']:
        if k.endswith('_CONTROL_ASSETS'):assert row.get('config',{}).get(k,'{}')=='{}'
    agent='tp-agent-'+os.environ['TP819_PROJECT']
    ledger=json.loads(subprocess.check_output(['docker','exec',agent,'cat','/run/agent/state/state.json.activation']))
    r=ledger['instances'][ID];cid=r['container_id']
    assert re.fullmatch(r'[0-9a-f]{64}',cid) and r['started'] and not r.get('revoked')
    x=json.loads(subprocess.check_output(['docker','inspect',cid]))[0];hc=x['HostConfig'];c=x['Config']
    assert x['Image']==IMAGE and x['State']['Running'] and c['User']=='65534:65534'
    assert hc['ReadonlyRootfs'] and 'ALL' in hc['CapDrop'] and not hc['Privileged'] and hc['NetworkMode']!='host'
    assert any(v in ('no-new-privileges','no-new-privileges:true','no-new-privileges=true') for v in hc['SecurityOpt'])
    env=dict(v.split('=',1) for v in c['Env'] if '=' in v)
    assert all(env[k]==v for k,v in (s.split('=',1) for s in P['env']))
    assert env[cidr]=='192.0.2.240/32'
    for k in P['env_user']:
        if k.endswith('_CONTROL_ASSETS'):assert json.loads(env.get(k,'{}'))=={}
    health=json.loads(subprocess.check_output(['docker','exec',cid,'wget','-qO-','http://127.0.0.1:9001/health']))
    assert health['status']=='ok' and health['serviceIdentifier']==ID
    print('PASS exact installed image '+IMAGE+' version 1.0.2; UID 65534:65534, rootfs RO, all caps dropped, health, operator CIDR/10s/default deny',flush=True)
if __name__=='__main__':
    a=sys.argv[1]
    if a=='clean':clean()
    elif a=='activate':activate(pathlib.Path(sys.argv[2]))
    elif a=='install':install(pathlib.Path(sys.argv[2]))
    elif a=='archive':archive()
    else:raise ValueError(a)
