"""Build pinned production connectors on Linux, without a Docker daemon."""
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import tarfile
import tempfile

from build_connector_catalog import ARCHES, asset, image_metadata, require
from build_incremental_connector_catalog import source_location
from preflight_incremental_connector_sources import app_digest

ROOT = Path(__file__).resolve().parents[1]
OCI = 'application/vnd.oci.image.'
DOC = 'usr/share/doc/'
LICENSE_PREFIXES = ('LICENSE', 'NOTICE', 'COPYING', 'PATENTS', 'EDL-', 'EPL-', 'DISCLAIMER',
                    'THIRD-PARTY', 'THIRD_PARTY', 'PROVENANCE', 'MODIFICATIONS')


def raw(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()


def sha(data):
    return 'sha256:' + hashlib.sha256(data).hexdigest()


def add(archive, path, data, mode=0o644):
    item = tarfile.TarInfo(path)
    item.size, item.mode = len(data), mode
    archive.addfile(item, io.BytesIO(data))


def blob(archive, kind, data):
    digest = sha(data)
    path = 'blobs/sha256/' + digest[7:]
    add(archive, path, data)
    return dict(mediaType=OCI + kind, digest=digest, size=len(data)), path


def notices(directory):
    return {p.name: p.read_bytes() for p in sorted(directory.iterdir())
            if p.name.upper().startswith(LICENSE_PREFIXES) and not p.is_symlink() and p.is_file()}


def build(source, arch, commit, binary):
    env = dict(os.environ, GOOS='linux', GOARCH=arch, CGO_ENABLED='0', GOFLAGS='',
               GOTOOLCHAIN='local', GOWORK='off', GOENV='off')

    def go(*args):
        return subprocess.check_output(['go', *args], cwd=source, env=env, text=True, timeout=300)

    go('build', '-mod=readonly', '-buildvcs=true', '-trimpath', '-ldflags=-s -w', '-o', binary, '.')
    info = json.loads(go('version', '-m', '-json', binary))
    settings = {setting['Key']: setting['Value'] for setting in info['Settings']}
    for key, expected in {'vcs.revision': commit, 'vcs.modified': 'false', 'CGO_ENABLED': '0',
                          'GOOS': 'linux', 'GOARCH': arch}.items():
        require(settings.get(key) == expected, f'unexpected build setting: {key}')
    require('-tags' not in settings, 'unexpected build tags')
    app = binary.read_bytes()
    require(app[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<H', app, 18)[0] ==
            {'amd64': 62, 'arm64': 183}[arch], 'wrong ELF architecture')

    # Collect notices from the exact modules linked into this binary. Some older
    # SDK distributions only provide a module identity, without a license file.
    files = notices(source)
    require(b'Apache License' in files['LICENSE'] and b'Version 2.0' in files['LICENSE']
            and files['NOTICE'].strip(), 'missing connector license or notice')
    docs = {DOC + 'plugin/' + name: content for name, content in files.items()}
    docs[DOC + 'plugin/build.json'] = raw(info)
    docs[DOC + 'go/LICENSE'] = (Path(go('env', 'GOROOT').strip()) / 'LICENSE').read_bytes()
    for dep in info.get('Deps', []):
        require(not dep.get('Replace'), 'module replacements are not supported')
        module = dep['Path']
        mod = json.loads(go('list', '-mod=readonly', '-m', '-json', module))
        require(mod['Version'] == dep['Version'] and mod['Sum'] == dep['Sum'], 'module mismatch')
        prefix = DOC + 'modules/' + module + '@' + dep['Version'] + '/'
        docs.update({prefix + name: data for name, data in notices(Path(mod['Dir'])).items()})
    return app, docs


def package(dest, name, arch, app, docs, ca):
    tag = f'thingspanel/{name}-connector:1.0.1-{arch}'
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w') as layer:
        add(layer, 'app', app, 0o755)
        add(layer, 'etc/ssl/certs/ca-certificates.crt', ca)
        for path, content in sorted(docs.items()):
            add(layer, path, content)
    data = buf.getvalue()
    config = {
        'architecture': arch, 'os': 'linux',
        'config': {'Entrypoint': ['/app'], 'WorkingDir': '/', 'User': '65534:65534',
                   'Env': ['PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin']},
        'rootfs': {'type': 'layers', 'diff_ids': [sha(data)]},
        'history': [{'created_by': 'ThingsPanel release'}],
    }
    tmp = dest.with_suffix('.partial')
    with tarfile.open(tmp, 'w') as tar:
        layer, layer_path = blob(tar, 'layer.v1.tar+gzip', gzip.compress(data, compresslevel=3, mtime=0))
        cfg, cfg_path = blob(tar, 'config.v1+json', raw(config))
        manifest = dict(schemaVersion=2, mediaType=OCI + 'manifest.v1+json', config=cfg, layers=[layer])
        ref, _ = blob(tar, 'manifest.v1+json', raw(manifest))
        ref.update(platform=dict(os='linux', architecture=arch),
                   annotations={'org.opencontainers.image.ref.name': tag,
                                'io.containerd.image.name': 'docker.io/' + tag})
        add(tar, 'index.json', raw(dict(schemaVersion=2, manifests=[ref])))
        add(tar, 'oci-layout', raw(dict(imageLayoutVersion='1.0.0')))
        add(tar, 'manifest.json', raw([dict(Config=cfg_path, RepoTags=[tag], Layers=[layer_path])]))
    metadata = image_metadata(tmp, arch, name)
    require(app_digest(tmp) == hashlib.sha256(app).hexdigest(), 'packaged application changed')
    tmp.replace(dest)
    print(dest.name, metadata['image_archive_sha256'], flush=True)


def main():
    connectors = json.loads((ROOT / 'packaging/apache-connectors.json').read_text())['connectors']
    original = json.loads((ROOT / 'packaging/mihome-release.json').read_text())['connectors']
    require(len(connectors) == 18 and connectors.keys() == original.keys(), 'wrong upgrade set')
    ca = Path('/etc/ssl/certs/ca-certificates.crt').read_bytes()
    require(ca.count(b'BEGIN CERTIFICATE') > 90, 'missing root certificates')
    images = ROOT / 'images'
    images.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        for name, item in sorted(connectors.items()):
            repo_name, subdir = source_location(name)
            require(item['repository'] == 'ThingsPanel/' + repo_name and item['source_path'] == subdir,
                    'unexpected source')
            repo = ROOT / 'repos' / repo_name
            commit = item['source_commit']
            git = ['git', '-C', repo]
            require(subprocess.check_output(git + ['rev-parse', 'HEAD'], text=True).strip() == commit,
                    'wrong source commit')
            require(not subprocess.check_output(git + ['status', '--porcelain']), 'dirty checkout')
            print(name, commit, flush=True)
            for arch in ARCHES:
                app, docs = build(repo / subdir, arch, commit, Path(work) / 'app')
                package(images / asset(name, arch), name, arch, app, docs, ca)
            require(not subprocess.check_output(git + ['status', '--porcelain']), 'build mutated source')


if __name__ == '__main__':
    main()
