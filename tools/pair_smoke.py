"""Preactivation only. Signed draft, original local image imports, disposable runners."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
from review_connector_pair import prepare, plugin_catalog, digest, require, reviewed, verify_tar
from stage_connector_pair import api, API, validate_releases

d = Path(os.environ['RUNNER_TEMP']) / 'pair-stock'
arch = {'X64': 'amd64', 'ARM64': 'arm64'}[os.environ['RUNNER_ARCH']]
lock = reviewed()
name = 'catalog-linux-' + arch
classic = name + '.json'
ctr = name + '-containerd.json'


def fetch():
    assets = validate_releases(lock, api(API+'504965385'), api(API+'507548392'),
                               'a74bfdd3ac27bd6cb6cd4017c6fd7eafe08390f1')
    require(len(assets) == 12, 'incomplete draft')
    prepare(d)
    for key, a in assets.items():
        if '-linux-'+arch not in key:
            continue
        data = subprocess.check_output(['gh','api',API+'assets/'+str(a['id']),'-H','Accept: application/octet-stream'])
        require('sha256:'+digest(data) == a['digest'], 'download mismatch')
        if key.endswith('.json'):
            require(data == (d/key).read_bytes(), 'unexpected signed bytes')
        else:
            (d/key).write_bytes(data)
    for key in [classic,ctr]:
        plugin_catalog.load_verified(d/key, d/'trust.pem')
    for a,b in zip(*[lock['catalogs'][k]['additions'] for k in [classic,ctr]],strict=True):
        verify_tar(d/(a['id']+'-image-linux-'+arch+'.tar'),a,b['image_id'])
    print(arch, 'signed catalogs and two original archives verified')


def original(key):
    url = 'https://github.com/ThingsPanel/thingspanel-installer/releases/download/plugin-connectors-v1.0.21/'+key
    subprocess.run(['curl','--retry','3','--max-time','120','-fsSL',url,'-o',d/key],check=True)
    require('sha256:'+digest((d/key).read_bytes()) == lock['originals'][key]['digest'],key)


def stock():
    keys = [k for k in lock['originals'] if k.endswith('-linux-'+arch+'.tar') or k=='tp-agent-linux-'+arch]
    require(len(keys)==101,'unexpected baseline')
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(original,keys))
    print('verified 100 retained archives and agent',arch)


def load():
    ids = []
    for a in lock['catalogs'][classic]['additions']:
        key = a['id']
        subprocess.run(['docker','load','-i',d/(key+'-image-linux-'+arch+'.tar')],check=True)
        ids.append(subprocess.check_output(['docker','image','inspect','-f','{{.Id}}',key+':'+a['version']+'-'+arch],text=True).strip())
    selected, = [k for k in [classic,ctr] if ids == [p['image_id'] for p in lock['catalogs'][k]['additions']]]
    (d/'selected').write_text(selected)
    print('verified loaded IDs', selected, ids)


if __name__ == '__main__':
    {'fetch':fetch,'stock':stock,'load':load}[sys.argv[1]]()
