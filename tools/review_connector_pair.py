"""Build the isolated connector catalog candidates. No signing or publication."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import tarfile

import connector_bundle as bundle
import plugin_catalog

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / 'packaging/pair-v123/review.json'
LOCK_SHA = 'b3ca8fcf76ba49a0da13a7e2b10f5e12ed07e4c07d4fdb20d5d813664b8d45cd'
PLUGINS = {'abb-comli': '1.0.0', 'actility-thingpark': '0.1.0'}
TAG = 'plugin-connectors-v1.0.23'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def reviewed():
    raw = LOCK.read_bytes()
    require(digest(raw) == LOCK_SHA, 'reviewed lock changed')
    return json.loads(raw)


def verify_tar(path, entry, manifest_id, *, original=False):
    raw = path.read_bytes()
    require(digest(raw) == entry['image_archive_sha256'] and len(raw) == entry['image_archive_size'], 'archive drift')
    with tarfile.open(path, 'r:') as archive:
        parts = {}
        for m in archive:
            if m.isdir():
                continue
            require(m.isfile() and m.name not in parts and re.fullmatch(
                r'(?:repositories|index\.json|manifest\.json|oci-layout|blobs/sha256/[0-9a-f]{64})', m.name), 'unexpected tar member')
            data = archive.extractfile(m).read()
            if m.name.startswith('blobs/'):
                require(m.name.endswith('/' + digest(data)), 'invalid blob')
            parts[m.name] = data
    def read(desc):
        data = parts['blobs/sha256/' + desc['digest'].removeprefix('sha256:')]
        require(len(data) == desc['size'] and 'sha256:' + digest(data) == desc['digest'], 'descriptor drift')
        return data

    index, = json.loads(parts['index.json'])['manifests']
    require(index['digest'] == manifest_id, 'containerd ID mismatch')
    manifest = json.loads(read(index))
    config = json.loads(read(manifest['config']))
    require(manifest['config']['digest'] == entry['image_id'], 'classic ID mismatch')
    require(config['os'] + '/' + config['architecture'] == entry['image_platform'], 'platform mismatch')
    runtime = config['config']
    key = entry['id']
    require(runtime['User'] == '65534:65534' and runtime['Entrypoint'] == ['/app']
            and not any(runtime.get(x) for x in ('Volumes', 'OnBuild', 'Cmd', 'ExposedPorts', 'Privileged', 'CapAdd', 'Devices')),
            'unexpected runtime configuration')
    if original:
        require(runtime.pop('Labels', None) == {
            'org.opencontainers.image.source': 'https://github.com/ThingsPanel/thingspanel-connector-' + key,
            'org.opencontainers.image.revision': entry['source_commit']}, 'unexpected original labels')
    else:
        require('Labels' not in runtime, 'stock agent rejects inherited labels')
    docker, = json.loads(parts['manifest.json'])
    tag = entry['version'] + '-' + config['architecture']
    layers = ['blobs/sha256/' + digest(read(layer)) for layer in manifest['layers']]
    require(layers and docker['Layers'] == layers and docker['Config'] == 'blobs/sha256/' + entry['image_id'][7:]
            and docker['RepoTags'] == [key + ':' + tag], 'Docker image mismatch')
    require(json.loads(parts['repositories']) == {key: {tag: layers[-1].split('/')[-1]}}, 'repositories mismatch')

    return config, layers


def verify_derivation(originals, stock):
    raw = (ROOT / 'packaging/pair-v122/review.json').read_bytes()
    require(digest(raw) == '57b1f398bc5304e88d61552aa1e0fd6e2e14d722baa146a338d8918b40d22cc4', 'original lock drift')
    old, new = json.loads(raw), reviewed()
    for arch in ('amd64', 'arm64'):
        def rows(plan, suffix):
            return plan['catalogs'][f'catalog-linux-{arch}{suffix}.json']['additions']
        for a, b, x, y in zip(rows(old, ''), rows(old, '-containerd'), rows(new, ''), rows(new, '-containerd'), strict=True):
            name = bundle._release_image_name(a['id'], arch)
            require(dict(a, image_id=x['image_id'], image_archive_size=x['image_archive_size'],
                         image_archive_sha256=x['image_archive_sha256']) == x, 'catalog metadata drift')
            require(verify_tar(originals / name, a, b['image_id'], original=True) ==
                    verify_tar(stock / name, x, y['image_id']), 'config or layer drift')


def prepare(out, stock=None):
    lock = reviewed()
    out.mkdir(exist_ok=True)
    root = out / 'trust.pem'
    tree = ast.parse((ROOT / 'config/native/update.py').read_text())
    root.write_bytes(next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                          and getattr(n.targets[0], 'id', '') == 'PLUGIN_TRUST_PEM'))
    require(digest(root.read_bytes()) == '2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3', 'trust root drift')
    for arch in ('amd64', 'arm64'):
        name = 'catalog-linux-' + arch
        classic, ctr = [lock['catalogs'][name + s + '.json']['additions'] for s in ('', '-containerd')]
        for a, b in zip(classic, ctr, strict=True):
            require(dict(a, image_id=b['image_id']) == b, 'store metadata mismatch')
            if stock:
                verify_tar(stock / bundle._release_image_name(a['id'], arch), a, b['image_id'])
        for suffix in ('', '-containerd'):
            filename = name + suffix + '.json'
            record = lock['catalogs'][filename]
            baseline = ROOT / 'plugins/connectors' / filename
            for f in [baseline, Path(str(baseline) + '.sig')]:
                require('sha256:' + digest(f.read_bytes()) == lock['originals'][f.name]['digest'], 'baseline changed')
            c = plugin_catalog.load_verified(baseline, root)
            require(c['release_tag'] == 'plugin-connectors-v1.0.21' and len(c['plugins']) == 100, 'baseline mismatch')
            for p in c['plugins']:
                require(lock['originals'][bundle._release_image_name(p['id'], arch)]['digest'] ==
                        'sha256:' + p['image_archive_sha256'], 'retained archive mismatch')
            require(lock['originals']['tp-agent-linux-' + arch]['digest'] == 'sha256:' + c['agent_sha256'], 'agent drift')
            extra = record['additions']
            require(len(extra) == 2 and {e['id']: e['version'] for e in extra} == PLUGINS, 'wrong pair')
            for p in extra:
                plugin_catalog.check_entry(p)
            c['plugins'].extend(extra)
            c.update(release_tag=TAG, version='1.6.18', published_at=lock['published_at'])
            bundle._validate_catalog(c, 'linux/' + arch)
            wire = json.dumps(c, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode() + b'\n'
            require(digest(wire) == record['sha256'], 'candidate mismatch')
            (out / filename).write_bytes(wire)
            print(filename, digest(wire), len(c['plugins']))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--stock', type=Path)
    args = parser.parse_args()
    prepare(args.out, args.stock)
    print('unsigned only, archive check:', 'passed' if args.stock else 'not run')
