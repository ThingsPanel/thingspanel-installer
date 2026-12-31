"""Review preflight: reject stale/mixed default catalogs before new signing.
Never uploads, signs, or switches default catalog. Run with separately downloaded public
release and live default manifests, both validated with the pinned stock trust root.
"""
import argparse, json, pathlib, sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent))
import plugin_catalog

def require(ok, error):
    if not ok:
        raise ValueError(error)

APPROVED_VERSIONS = {
    'broadlink-local': '1.1.0',
    'meross-local': '1.0.0',
    'mysensors-mqtt': '1.1.0',
    'echonet-lite': '1.1.1',
}

def verify_rows(n, official, c):
    prior={e['id']:e for e in official['plugins']}
    after={e['id']:e for e in c['plugins']}
    require(len(prior)==len(official['plugins']) and len(after)==len(c['plugins']),f'{n}: duplicate ID')
    require(set(after)-set(prior)==set(APPROVED_VERSIONS) and set(prior)<=set(after),f'{n}: unexpected add/remove')
    require(all(after[x]==row for x,row in prior.items()),f'{n}: existing row drift (version/archive/config)')
    require(all(after[x]['version']==v for x,v in APPROVED_VERSIONS.items()),f'{n}: wrong candidate versions')

def verify(public, default, candidate, trust):
    names=[f'catalog-linux-{arch}{suffix}.json' for arch in ('amd64','arm64') for suffix in ('','-containerd')]
    versions=set()
    for n in names:
        official=plugin_catalog.load_verified(public/n,trust)
        live=plugin_catalog.load_verified(default/n,trust)
        versions.add((official['release_tag'],official['version']))
        require(official==live,f'{n}: public signed catalog differs from actual default signed catalog; wait for convergence')
        c=json.loads((candidate/n).read_text())
        plugin_catalog.validate_catalog_bundle(c)
        verify_rows(n, official, c)
        require(c['agent_sha256']==official['agent_sha256'],f'{n}: Agent drift')
        require(tuple(map(int,c['version'].split('.')))>tuple(map(int,official['version'].split('.'))),f'{n}: stale release version')
        require(c['release_tag']!=official['release_tag'],f'{n}: existing tag reuse')
    require(len(versions)==1,'mixed official baseline versions')
    return {'verified':True,'variants':len(names),'baseline':next(iter(versions)),'added':APPROVED_VERSIONS}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for field in ('public','default','candidate','trust'):p.add_argument('--'+field,required=True,type=pathlib.Path)
    a=p.parse_args()
    try:
        print(json.dumps(verify(a.public,a.default,a.candidate,a.trust),ensure_ascii=False))
    except (ValueError,KeyError,TypeError,OSError) as ex:
        sys.exit(str(ex))
