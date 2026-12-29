"""Fetch pinned signed baseline metadata and agents; never publish or sign."""
import hashlib,json,pathlib,urllib.request,re,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parent
REPO=ROOT.parent.parent
P=json.loads((ROOT/'baseline-pins.json').read_text())
def verify(path,meta):
    return path.is_file() and path.stat().st_size==meta['size'] and hashlib.file_digest(path.open('rb'),'sha256').hexdigest()==meta['sha256']
def download(name):
    assert re.fullmatch(r'[a-zA-Z0-9._-]+',name)
    dest=ROOT/'baseline'/name
    meta=P['assets'][name]
    if not verify(dest,meta):
        subprocess.run(['curl','-fsSL','--retry','2','--max-time','120','https://github.com/ThingsPanel/thingspanel-installer/releases/download/'+P['tag']+'/'+name,'-o',str(dest)],check=True)
    assert verify(dest,meta),name
    return dest
def main():
    (ROOT/'baseline').mkdir(exist_ok=True)
    with urllib.request.urlopen('https://api.github.com/repos/ThingsPanel/thingspanel-installer/releases/tags/'+P['tag'],timeout=30) as f:r=json.load(f)
    assert r['target_commitish']==P['commit'] and r['tag_name']==P['tag']
    m={a['name']:{'sha256':a['digest'][7:],'size':a['size']} for a in r['assets'] if a.get('digest','').startswith('sha256:')}
    assert all(m[k]==v for k,v in P['assets'].items())
    # Trust derives only from the installer's tracked public key, never release metadata.
    code=(REPO/'config/native/update.py').read_text()
    pem=re.search(r"PLUGIN_TRUST_PEM = b'''(-----BEGIN PUBLIC KEY-----.*?-----END PUBLIC KEY-----\s*)'''",code,re.S)
    assert pem
    (ROOT/'baseline'/'trust-root.pem').write_text(pem.group(1))
    for arch in ('amd64','arm64'):
        for suffix in ('','-containerd'):
            name=f'catalog-linux-{arch}{suffix}.json'
            cat=download(name);download(name+'.sig')
            # Check default installer tracked files haven't moved or changed.
            assert (REPO/'plugins/connectors'/name).read_bytes()==cat.read_bytes()
            assert (REPO/'plugins/connectors'/(name+'.sig')).read_bytes()==(ROOT/'baseline'/(name+'.sig')).read_bytes()
            subprocess.run([sys.executable,str(REPO/'tools/plugin_catalog.py'),'verify','--trust-root',str(ROOT/'baseline'/'trust-root.pem'),'--catalog',str(cat)],check=True)
        download(f'tp-agent-linux-{arch}')
    # Only canonical pinned desired fields, no unnecessary remote metadata.
    (ROOT/'baseline'/'release.json').write_text(json.dumps({'tag_name':P['tag'],'target_commitish':P['commit'],'assets':[{'name':name,'digest':'sha256:'+v['sha256'],'size':v['size']} for name,v in sorted(P['assets'].items())]},indent=2)+'\n')
if __name__=='__main__':main()
