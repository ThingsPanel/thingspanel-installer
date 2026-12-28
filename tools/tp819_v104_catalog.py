"""Reviewed TP819 incremental v1.0.4 release preparation; no signing or remote writes."""
import argparse,copy,hashlib,io,json,os,re,subprocess,tarfile,time,tempfile,urllib.parse,urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from build_connector_catalog import image_metadata
import connector_bundle,plugin_bundle,plugin_catalog
ROOT=Path(__file__).resolve().parents[1]
TAG='plugin-connectors-v1.0.4'; OLD='plugin-connectors-v1.0.3'; VERSION='1.6.0'; OLD_VERSION='1.5.1'
TRUST='2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
ARCHES=('amd64','arm64'); STORES=('classic','containerd'); LOCK=ROOT/'packaging/tp819-v104-lock.json'
CIDR=r'[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8])(?: *, *[0-9A-Fa-f:.]+/(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8]))*'
FIELDS=dict(zip('http-poll danfoss-tlx-local discovergy-cloud dsmr-local edimax-local energy-data fritz-aha-local goodwe-aa55-local homematic-local indevolt-local nrgkick-connect-local openems-local openevse-local ovms-cloud pantabox-local rct-power-local sessy-local shelly-local sma-speedwire-local solarman-v5-local sonoff-local tapo-local tinkerforge-warp-ws-local tplink-kasa-local tq-em-local volkszaehler-ws'.split(),'HTTP_POLL DANFOSS INEXOGY DSMR EDIMAX ENERGY_DATA FRITZ GOODWE_AA55 HOMEMATIC INDEVOLT NRGKICK OPENEMS OPENEVSE OVMS PANTABOX RCT SESSY SHELLY SMA_SPEEDWIRE SOLARMAN SONOFF TAPO WARP KASA TQ_EM VZ'.split()))
DESC={
'Operator-approved exact device/API destination CIDRs, comma separated; /0 forbidden. No shared management or cloud metadata networks. Required explicit value.',
'Operator-approved exact device/API destination CIDRs, comma separated; /0 forbidden. No management or cloud metadata networks. Required explicit value.',
'Operator-approved exact device/API CIDRs, comma separated; /0 forbidden; no management/metadata networks. Explicit value required.'}
def require(x,m):
    if not x:raise ValueError(m)
def hashbytes(b):return hashlib.sha256(b).hexdigest()
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def jbytes(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def load(p):return json.loads(p.read_text())
def hex64(x):return isinstance(x,str) and re.fullmatch('[0-9a-f]{64}',x)
def dig(x):return isinstance(x,str) and re.fullmatch('sha256:[0-9a-f]{64}',x)
def regular(p):require(p.is_file() and not p.is_symlink(),'missing/unsafe file '+p.name)
def variant(arch,store):return f'catalog-linux-{arch}'+('-containerd' if store=='containerd' else '')+'.json'
def lock_data():
    l=load(LOCK); require(l['schema']=='tp819-maintainer-release-lock-v1' and l['release_tag']==TAG and l['catalog_version']==VERSION and l['previous_tag']==OLD and l['previous_version']==OLD_VERSION and l['stock_public_root_sha256']==TRUST,'unexpected lock envelope')
    require(len(l['candidates'])==26 and {x['id'] for x in l['candidates']}==set(FIELDS),'candidate scope')
    require(len(l['old_archives'])==138 and len({x['asset'] for x in l['old_archives']})==138 and set(l['agents'])=={'tp-agent-linux-amd64','tp-agent-linux-arm64'},'old asset scope')
    require(set(l['baselines'])=={f'linux/{a}/{s}' for a in ARCHES for s in STORES},'baseline scope')
    for c in l['candidates']:entry(c,'0'*40)
    return l
def entry(c,revision):
    name=c['id'];key=FIELDS[name]+'_ALLOWED_CIDRS';t=copy.deepcopy(c['template'])
    require(c['version']=='1.0.1' and re.fullmatch('[0-9a-f]{40}',c['source_commit']) and hex64(c['template_sha256']) and c['repository']=='ThingsPanel/thingspanel-connector-'+name and c['public_index'].startswith('ghcr.io/thingspanel/thingspanel-connector-'+name+'@') and dig(c['public_index'].split('@')[-1]),'source/index mapping')
    m=c['public_manifest'];require(m['plugin_id']==name and m['version']=='1.0.1' and m['repository_url']=='https://github.com/'+c['repository'] and m['documentation_url']==m['repository_url']+'/blob/'+c['source_commit']+'/README.md' and m['image']==c['public_index'] and m['license']=='Apache-2.0' and set(m['architectures'])==set(ARCHES),'public manifest mismatch')
    require(set(t)=={'id','version','kind','description','image_id','image_platform','entrypoint','args','env','env_user','health','platform','identity'},'unexpected template fields')
    require(t['id']==name and t['version']=='1.0.1' and t['entrypoint']=='/app' and t['kind']=='service' and t['args']==[] and t['image_id']=='sha256:'+'0'*64,'service identity')
    fixed=[f'CONNECTOR_SERVICE_IDENTIFIER={name}',f'CONNECTOR_INSTANCE_ID={name}-1','THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883']
    if name=='discovergy-cloud':fixed+=['SERVICE_SYNC_INTERVAL=5s']
    require(t['env']==fixed and set(t['env_user'])==({key,'SMA_SPEEDWIRE_INTERFACE'} if name=='sma-speedwire-local' else {key}),'fixed env or unknown user field')
    f=t['env_user'][key];require(set(f)=={'required','secret','description','pattern'} and f['required'] is True and f['secret'] is False and f['description'] in DESC and f['pattern']==CIDR,'CIDR field not reviewed')
    if name=='sma-speedwire-local':require(t['env_user']['SMA_SPEEDWIRE_INTERFACE']=={'required':True,'secret':False,'description':'Explicit approved up multicast network interface; passive only; no default.','pattern':'[A-Za-z0-9_.:-]{1,15}'},'interface field not reviewed')
    require(t['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'} and t['health']=={'port':9001,'path':'/health'},'identity/health')
    p=t['platform'];sp=p['service_plugin']
    require(set(p) in ({'binding','service_identifier','http_port','service_plugin'},{'binding','service_identifier','http_port','service_plugin','network_alias'}) and p['binding']=='none' and p['service_identifier']==name and p['http_port']==9001 and p.get('network_alias',name)==name,'platform override')
    require(set(sp)=={'name','service_type','description','config'} and sp['service_type']==2 and sp['config']=={'sub_topic_prefix':f'plugin/{name}/','http_address':'{alias}:{http_port}'},'service config override')
    require(set(c['images'])==set(ARCHES),'architectures')
    for a,im in c['images'].items():
        require(im['release_asset']==plugin_bundle._release_image_name(name,a) and im['repo_tag']=='ghcr.io/thingspanel/thingspanel-connector-'+name+':compatibility-test-'+a and dig(im['image_id']) and dig(im['manifest_id']) and hex64(im['image_archive_sha256']) and type(im['image_archive_size']) is int and 0<im['image_archive_size']<=512<<20,'archive metadata')
        require(all(not k.startswith('/') and '..' not in Path(k).parts and hex64(v) for k,v in im['license_file_sha256'].items()) and c['source_license_sha256']['LICENSE'] in im['license_file_sha256'].values() and c['source_license_sha256']['NOTICE'] in im['license_file_sha256'].values(),'license pins')
    if name!='discovergy-cloud':t['env'].append('SERVICE_SYNC_INTERVAL=10s')
    p['network_alias']=name;sp['name']=m['name']+' ['+name+']'
    t.update(delivery='on-demand',display_name=sp['name'],source_commit=c['source_commit'],installer_commit=revision)
    return t
def verify_sources(c,work):
    # Fetch exact public git objects only, do not check out or execute connector repository content.
    p=work/c['id'];p.mkdir()
    env={**os.environ,'GIT_TERMINAL_PROMPT':'0'}
    def git(*args):return subprocess.check_output(['git','-C',str(p),'-c','core.hooksPath=/dev/null',*args],env=env,stderr=subprocess.DEVNULL,timeout=75)
    git('init','-q');git('remote','add','origin','https://github.com/'+c['repository']+'.git')
    for attempt in range(3):
        try:git('-c','http.version=HTTP/1.1','fetch','--depth=1','origin',c['source_commit']);break
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            if attempt==2:raise RuntimeError('pinned public git fetch failed: '+c['id'])
            time.sleep(2)

    require(git('rev-parse','FETCH_HEAD').decode().strip()==c['source_commit'],'wrong source fetch')
    def blob(path):return git('show',c['source_commit']+':'+path)
    raw=blob('plugin-catalog-entry.example.json');require(hashbytes(raw)==c['template_sha256'] and json.loads(raw)==c['template'],'source template mismatch')
    for path,expected in c['source_license_sha256'].items():
        require(path in ('LICENSE','NOTICE','LICENSE_SCOPE.md') or path.startswith('licenses/'),'unexpected license path')
        require(hashbytes(blob(path))==expected,'source license mismatch: '+path)
    require(b'Apache License' in blob('LICENSE') and b'Version 2.0' in blob('LICENSE'),'source license')
def fetch_market(l):
    # Public, anonymous approved catalog only; never consult or access admin credentials.
    with urllib.request.urlopen('https://r.thingspanel.cn/api/market/plugins?page=1&page_size=100',timeout=30) as r:data=json.loads(r.read(2<<20))
    require(data['code']==0 and isinstance(data['data'],list),'market response')
    for c in l['candidates']:
        m=c['public_manifest'];hits=[x for x in data['data'] if x.get('plugin_id')==c['id']]
        require(len(hits)==1 and hits[0]['status']=='approved' and all(hits[0].get(k)==v for k,v in m.items()),'market no longer exact approved: '+c['id'])
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        url=urllib.parse.urlsplit(newurl)
        require(url.scheme=='https' and url.hostname in ('ghcr.io','pkg-containers.githubusercontent.com'),'registry redirect host')
        return urllib.request.Request(newurl,headers={'Accept':req.get_header('Accept') or 'application/json'})
def reconstruct(c,images):
    """Reconstruct exact prior tested OCI tar bytes from public immutable blobs."""
    image=c['public_index'];repo=image.split('@')[0].removeprefix('ghcr.io/');index_digest=image.split('@')[1]
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),Redirect())
    def open_retry(req):
        for pause in (0,1,2,4):
            time.sleep(pause)
            try:return opener.open(req,timeout=60)
            except OSError as e:last=e
        raise RuntimeError('public registry read failed') from last
    query=urllib.parse.urlencode({'service':'ghcr.io','scope':'repository:'+repo+':pull'})
    with open_retry('https://ghcr.io/token?'+query) as r:token=json.loads(r.read(65536))['token']
    accept='application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json'
    def fetch(kind,digest,size=None):
        require(dig(digest),'bad descriptor digest')
        req=urllib.request.Request(f'https://ghcr.io/v2/{repo}/{kind}/{digest}',headers={'Authorization':'Bearer '+token,'Accept':accept})
        bound=4<<20 if size is None else size;require(type(bound)is int and 0<bound<=512<<20,'blob size')
        with open_retry(req) as r:b=r.read(bound+1)
        require(len(b)<=bound and (size is None or len(b)==size) and 'sha256:'+hashbytes(b)==digest,'blob digest/size mismatch')
        return b
    def blobname(digest):return 'blobs/sha256/'+digest[7:]
    def add(a,n,b):
        t=tarfile.TarInfo(n);t.size=len(b);t.mode=0o644;t.mtime=0;a.addfile(t,io.BytesIO(b))
    idx=json.loads(fetch('manifests',index_digest));require(sorted((x['platform']['os'],x['platform']['architecture']) for x in idx['manifests'])==[('linux','amd64'),('linux','arm64')],'index platform mismatch')
    for d in idx['manifests']:
        arch=d['platform']['architecture'];im=c['images'][arch];require(d['digest']==im['manifest_id'],'child pin mismatch')
        mraw=fetch('manifests',d['digest'],d['size']);m=json.loads(mraw);cfg=m['config'];layers=m['layers']
        require(cfg['digest']==im['image_id'] and len(layers)>0 and sum(x['size'] for x in [d,cfg,*layers])<500<<20,'manifest descriptor mismatch')
        archive=images/im['release_asset'];require(not archive.exists(),'refuse existing candidate archive')
        with tarfile.open(archive,'w') as a:
            add(a,'oci-layout',jbytes({'imageLayoutVersion':'1.0.0'}));add(a,'index.json',jbytes({'schemaVersion':2,'manifests':[d]}))
            add(a,'manifest.json',jbytes([{'Config':blobname(cfg['digest']),'RepoTags':[im['repo_tag']],'Layers':[blobname(z['digest']) for z in layers]}]));add(a,blobname(d['digest']),mraw)
            stored={d['digest']}
            for z in [cfg,*layers]:
                if z['digest'] not in stored:add(a,blobname(z['digest']),fetch('blobs',z['digest'],z['size']));stored.add(z['digest'])
        verify_candidate_archive(c,arch,archive)
def verify_candidate_archive(c,a,p):
    regular(p);im=c['images'][a];meta=image_metadata(p,a,c['id'])
    for k in ('image_id','manifest_id','image_archive_sha256','image_archive_size'):require(meta[k]==im[k],'stock archive mismatch: '+p.name)
    expected=im['license_file_sha256'];observed={}
    with tarfile.open(p) as f:
        man=json.load(f.extractfile('manifest.json'))[0]
        for n in man['Layers']:
            b=f.extractfile(n).read();require(hashbytes(b)==n.split('/')[-1],'layer blob digest mismatch')
            with tarfile.open(fileobj=io.BytesIO(b),mode='r:*') as t:
                for x in t:
                    name=x.name.removeprefix('./').lstrip('/')
                    # Any OCI whiteout in license trees is a hard stop; no extraction.
                    if '.wh.' in name and ('license' in name.lower() or any(k.startswith(str(Path(name).parent)+'/') for k in expected)):raise ValueError('license whiteout')
                    if name in expected:
                        require(x.isfile() and x.uid==0 and x.gid==0 and x.mode&4,'unsafe license file')
                        observed[name]=hashbytes(t.extractfile(x).read())
    require(observed==expected,'source-pinned image license bytes mismatch: '+p.name)
def baselines(l,trust):
    require(sha(trust)==TRUST,'wrong public trust root');b={};ids=None
    for a in ARCHES:
        for s in STORES:
            path=ROOT/'plugins/connectors'/variant(a,s);ref=l['baselines'][f'linux/{a}/{s}']
            require(sha(path)==ref['catalog_sha256'] and sha(Path(str(path)+'.sig'))==ref['signature_sha256'],'baseline changed')
            cat=plugin_catalog.load_verified(path,trust);got=[x['id'] for x in cat['plugins']]
            require(cat['release_tag']==OLD and cat['version']==OLD_VERSION and cat['agent_sha256']==ref['agent_sha256'] and cat['target_platform']=='linux/'+a and cat.get('image_store','classic')==s and len(got)==len(set(got))==69,'baseline identity')
            require(ids is None or ids==got,'baseline order');ids=got;b[(a,s)]=cat
    require(not set(ids)&set(FIELDS),'candidate ID collision')
    return b
def verify_live_baseline(l,trust):
    # The original stock downloader is the official Pages catalog client.
    # Do not use arbitrary user agents, alternate origins or fallback on denial.
    require(sha(trust)==TRUST,'wrong public trust root for live catalog verification')
    require(sha(ROOT/'tools/connector_bundle.py')=='dca5af8a5666cb3f943bf979abfa8b0ad20e65f30b89ec61de2a098b5f96b033','stock Pages downloader changed')
    with tempfile.TemporaryDirectory(prefix='tp819-live-signed-baseline-') as private:
        root=Path(private)
        for a in ARCHES:
            for s in STORES:
                n=variant(a,s);ref=l['baselines'][f'linux/{a}/{s}']
                for suffix,k,limit in (('', 'catalog_sha256',connector_bundle.MAX_CATALOG_BYTES),('.sig','signature_sha256',connector_bundle.MAX_SIGNATURE_BYTES)):
                    url=connector_bundle.DEFAULT_PAGES_BASE_URL+'/plugins/connectors/'+n+suffix
                    p=root/(n+suffix)
                    connector_bundle._download_stream(url,p,limit)
                    regular(p);require(0<p.stat().st_size<=limit and sha(p)==ref[k],'live previous catalog changed: '+n+suffix)
                live=plugin_catalog.load_verified(root/n,trust)
                require(live['release_tag']==OLD and live['version']==OLD_VERSION and live['target_platform']=='linux/'+a and live.get('image_store','classic')==s and live['agent_sha256']==ref['agent_sha256'] and len(live['plugins'])==69,'live signed previous identity mismatch')
    print('PASS official stock Pages client: all 8 exact bytes, 4 signatures, original 69 entries',flush=True)
def planned(l,b,revision,published):
    require(re.fullmatch('[0-9a-f]{40}',revision),'installer revision')
    now=int(time.time());expires=min(x['expires_at'] for x in b.values())
    require(type(published)is int and max(x['published_at'] for x in b.values())<published<=now<expires,'publication time not monotonic/current')
    out={}
    for (a,s),old in b.items():
        cat=copy.deepcopy(old);cat.update(version=VERSION,release_tag=TAG,published_at=published,expires_at=expires)
        for c in l['candidates']:
            e=entry(c,revision);im=c['images'][a];e.update(image_id=im['manifest_id'] if s=='containerd' else im['image_id'],image_platform='linux/'+a,image_archive_sha256=im['image_archive_sha256'],image_archive_size=im['image_archive_size'])
            plugin_catalog.check_entry(e);cat['plugins'].append(e)
        require(cat['plugins'][:69]==old['plugins'] and len(cat['plugins'])==len({x['id'] for x in cat['plugins']})==95,'baseline preservation/count')
        plugin_catalog.validate_catalog_bundle(cat);out[variant(a,s)]=cat
    return out
def expected_inputs(l,include_agents=True):
    out={}
    def add(n,sha256,size):
        require(n not in out and re.fullmatch('[a-z0-9._-]+',n) and hex64(sha256) and type(size)is int and size>0,'asset pin/count');out[n]=(sha256,size)
    for x in l['old_archives']:add(x['asset'],x['sha256'],x['release_size'])
    for c in l['candidates']:
        for im in c['images'].values():add(im['release_asset'],im['image_archive_sha256'],im['image_archive_size'])
    if include_agents:
        for n,x in l['agents'].items():add(n,x['sha256'],x['size'])
    require(len(out)==(192 if include_agents else 190),'input count');return out
def verify_inputs(l,images,agents=None,check_new=True):
    expected=expected_inputs(l,agents is None)
    require({p.name for p in images.iterdir()}==set(expected),'unexpected/missing input assets')
    for name,(digest,size) in expected.items():
        p=images/name;regular(p);require(p.stat().st_size==size and sha(p)==digest,'input digest/size mismatch: '+name)
    if agents is not None:
        for n,x in l['agents'].items():
            p=agents/n;regular(p);require(p.stat().st_size==x['size'] and sha(p)==x['sha256'],'Agent mismatch')
    if check_new:
        for c in l['candidates']:
            for a,im in c['images'].items():verify_candidate_archive(c,a,images/im['release_asset'])
def verify_output(l,b,out,revision,trust,signed=False):
    names={variant(a,s) for a in ARCHES for s in STORES};expected=names|set(l['agents'])
    if signed:expected|={x+'.sig' for x in names}
    require({p.name for p in out.iterdir()}==expected,'unexpected/missing catalog/Agent outputs')
    for n,x in l['agents'].items():
        regular(out/n);require(sha(out/n)==x['sha256'] and (out/n).stat().st_size==x['size'],'Agent digest')
    first=load(out/variant('amd64','classic'));want=planned(l,b,revision,first['published_at'])
    for n,cat in want.items():
        path=out/n;regular(path);require(load(path)==cat,'candidate envelope mismatch: '+n)
        if signed:require(plugin_catalog.load_verified(path,trust)==cat,'signed catalog invalid')
    return want
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('phase',choices=['prepare','verify-unsigned','verify-signed']);p.add_argument('--images',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--work',type=Path);p.add_argument('--trust-root',type=Path,required=True);p.add_argument('--revision',required=True);a=p.parse_args()
    l=lock_data();b=baselines(l,a.trust_root)
    if a.phase=='prepare':
        # Existing old archive inputs already fetched by read-only runner; no new release actions.
        require(not a.out.exists() and a.work and not a.work.exists(),'fresh candidate output/work required')
        original={x['asset']:(x['sha256'],x['release_size']) for x in l['old_archives']}|{n:(x['sha256'],x['size']) for n,x in l['agents'].items()}
        require({p.name for p in a.images.iterdir()}==set(original),'wrong old input set')
        for n,(digest,size) in original.items():
            path=a.images/n;regular(path);require(path.stat().st_size==size and sha(path)==digest,'old archive/Agent mismatch '+n)
        verify_live_baseline(l,a.trust_root);fetch_market(l);a.work.mkdir()
        def prepare(c):verify_sources(c,a.work);reconstruct(c,a.images);print('PASS source and candidate archives '+c['id'],flush=True)
        with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(prepare,l['candidates']))
        verify_inputs(l,a.images)
        a.out.mkdir()
        for n in l['agents']:(a.out/n).write_bytes((a.images/n).read_bytes())
        for n,cat in planned(l,b,a.revision,int(time.time())).items():(a.out/n).write_text(json.dumps(cat,indent=2,sort_keys=True,ensure_ascii=False)+'\n')
        verify_output(l,b,a.out,a.revision,a.trust_root)
    else:
        verify_output(l,b,a.out,a.revision,a.trust_root,a.phase=='verify-signed')
    print('PASS original 69 entries, exact approved 26, four 95-entry catalog envelopes; no release mutation')
if __name__=='__main__':main()
