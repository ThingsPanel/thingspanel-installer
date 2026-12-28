"""Validate a fixed source commit and locked OCI/Docker connector archives; never sign locally."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tarfile
import time

import plugin_bundle
import plugin_catalog

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / 'packaging/connector-release.json'
TAG = 'plugin-connectors-v1.0.1'
BASE = {'homeassistant', 'http-adapter', 'modbus'}
ARCHES = ('amd64', 'arm64')
MAX_IMAGE = 512 << 20


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def asset(name, arch):
    return f'{name}-image-linux-{arch}.tar'


def image_metadata(path, arch, name, *, entrypoint='/app', repo_tag=None, managed_repositories=False):
    """Check that both Docker and OCI interpretations reference identical image data.

    Existing service connectors retain the default entrypoint and tag checks.
    A reviewed managed plugin can additionally pin its exact entrypoint/tag.
    """
    if managed_repositories:
        require(name == "modbus" and entrypoint == "/app/tp-plugin-modbus" and
                isinstance(repo_tag, str) and repo_tag.startswith("thingspanel/modbus-managed:"),
                "legacy repositories metadata is restricted to the reviewed managed Modbus tag")
    size = path.stat().st_size
    require(0 < size <= MAX_IMAGE, 'invalid archive size')
    with tarfile.open(path, mode='r:') as archive:
        members = {}
        for member in archive:
            if member.isdir():
                continue
            require(member.isfile() and member.name not in members and
                    (re.fullmatch(r'(?:index.json|manifest.json|oci-layout|blobs/sha256/[a-f0-9]{64})', member.name) or
                     (managed_repositories and member.name == 'repositories')),
                    'invalid or duplicate archive member')
            members[member.name] = member

        def read_json(key, **kwargs):
            require(members[key].size <= 4 << 20, 'oversized metadata')
            return json.load(archive.extractfile(members[key]), **kwargs)

        def verify_blob(descriptor):
            sha = descriptor['digest']
            require(re.fullmatch('sha256:[a-f0-9]{64}', sha), 'invalid blob ID')
            key = 'blobs/sha256/' + sha[7:]
            info = members[key]
            require(info.size == descriptor['size'], 'blob size mismatch')
            with archive.extractfile(info) as file:
                require(hashlib.file_digest(file, 'sha256').hexdigest() == sha[7:], 'blob digest mismatch')
            return key

        descriptor, = read_json('index.json')['manifests']
        require(descriptor['mediaType'] in ('application/vnd.oci.image.manifest.v1+json',
                                           'application/vnd.docker.distribution.manifest.v2+json'), 'not a manifest')
        manifest = read_json(verify_blob(descriptor))
        config_path = verify_blob(manifest['config'])
        config = read_json(config_path)
        layers = [verify_blob(layer) for layer in manifest['layers']]
        docker, = read_json('manifest.json')
        require(layers and docker['Config'] == config_path and docker['Layers'] == layers,
                'legacy Docker and OCI manifests differ')
        require(config['architecture'] == arch and config['os'] == 'linux', 'wrong image architecture')
        runtime = config['config']
        require(runtime['User'] == '65534:65534' and runtime['Entrypoint'] == [entrypoint] and
                not any(runtime.get(k) for k in ('Labels', 'Volumes', 'OnBuild', 'Cmd')), 'unsafe image defaults')
        require(len(docker['RepoTags']) == 1 and name in docker['RepoTags'][0] and
                not any(mark in docker['RepoTags'][0] for mark in ('fleetlab', 'live48', ':lab')), 'unexpected image tag')
        if repo_tag is not None:
            require(docker['RepoTags'] == [repo_tag], 'reviewed image tag mismatch')
        if managed_repositories and 'repositories' in members:
            # Docker save's legacy repositories record identifies the last layer
            # (not the config or OCI manifest digest). Require one exact mapping
            # to the last layer already hash-verified in both manifests.
            def unique_pairs(pairs):
                obj = {}
                for key, value in pairs:
                    require(key not in obj, 'duplicate repositories metadata key')
                    obj[key] = value
                return obj
            repo, tag = repo_tag.rsplit(':', 1)
            expected = {repo: {tag: layers[-1].rsplit('/', 1)[1]}}
            require(read_json('repositories', object_pairs_hook=unique_pairs) == expected,
                    'managed repositories metadata does not match exact tag/last layer')
        if managed_repositories:
            # Docker save may include content-addressed compressed variants not
            # referenced by the chosen manifest. Verify all their own digest names
            # without rewriting the trusted tested archive.
            for key, info in members.items():
                if key.startswith('blobs/sha256/'):
                    with archive.extractfile(info) as file:
                        require(hashlib.file_digest(file, 'sha256').hexdigest() == key.rsplit('/', 1)[1],
                                'unreferenced managed blob digest mismatch')

        require(not any('fleetlab' in item.lower() or 'sim-' in item for item in runtime.get('Env', [])),
                'lab image environment')
    return dict(image_id=manifest['config']['digest'], manifest_id=descriptor['digest'],
                image_archive_size=size, image_archive_sha256=digest(path))


def make_lock(source, commit, images, names):
    require(re.fullmatch('[0-9a-f]{40}', commit), 'expected a pinned source commit')
    lock = dict(source_commit=commit, connectors={})
    for name, label in sorted(names.items()):
        require(re.fullmatch(r'[a-z0-9][a-z0-9-]{0,51}', name) and name not in BASE | {'ha', 'http'},
                'invalid or reserved connector ID')
        template = source / 'connectors' / name / 'plugin-catalog-entry.example.json'
        entry = json.loads(template.read_text())
        require(entry['id'] == name and entry['version'] == '1.0.0', 'source entry mismatch')
        lock['connectors'][name] = dict(label=label, template_sha256=digest(template),
                                       images={a: image_metadata(images / asset(name, a), a, name) for a in ARCHES})
    require(lock['connectors'], 'no connectors')
    return lock


def entry_from_source(source, name, locked):
    template = source / 'connectors' / name / 'plugin-catalog-entry.example.json'
    require(locked['template_sha256'] == digest(template), 'source entry digest mismatch')
    entry = json.loads(template.read_text())
    require(entry['id'] == name and entry['version'] == '1.0.0' and entry['entrypoint'] == '/app'
            and entry['kind'] == 'service' and not entry['args'], 'unexpected service identity')
    require(entry['env'] == [f'CONNECTOR_SERVICE_IDENTIFIER={name}', f'CONNECTOR_INSTANCE_ID={name}-1',
                             'THINGSPANEL_BACKEND_URL=http://backend:9999', 'TP_MQTT_BROKER=tcp://mosquitto:1883'],
            'unexpected service environment')
    require(entry['identity'] == {'token_env': 'TP_PLUGIN_RUNTIME_TOKEN'}
            and entry['health'] == {'port': 9001, 'path': '/health'}, 'unexpected service configuration')
    platform = entry['platform']
    require(platform['binding'] == 'none' and platform['service_identifier'] == name and platform['http_port'] == 9001,
            'invalid platform registration')
    sp = platform['service_plugin']
    require(sp['service_type'] == 2 and sp['config'] == {'sub_topic_prefix': f'plugin/{name}/',
            'http_address': '{alias}:{http_port}'}, 'unexpected service config')
    entry['env'].append('SERVICE_SYNC_INTERVAL=10s')
    sp['name'] = locked['label'] + ' [' + name + ']'
    entry.update(delivery='on-demand', display_name=sp['name'])
    return entry


def build(args):
    lock = json.loads(LOCK.read_text())
    require(re.fullmatch('[0-9a-f]{40}', args.installer_commit), 'expected pinned installer commit')
    require(re.fullmatch('[0-9a-f]{40}', lock['source_commit']), 'expected pinned source commit')
    agent = args.out / ('tp-agent-linux-' + args.arch)
    now = int(time.time())
    additions = []
    for name, locked in lock['connectors'].items():
        require(re.fullmatch(r'[a-z0-9][a-z0-9-]{0,51}', name) and name not in BASE | {'ha', 'http'},
                'invalid or reserved connector ID')
        entry = entry_from_source(args.source, name, locked)
        meta = image_metadata(args.images / asset(name, args.arch), args.arch, name)
        require(meta == locked['images'][args.arch], f'archive changed for {name}')
        entry.update(image_id=meta['image_id'], image_archive_size=meta['image_archive_size'],
                     image_archive_sha256=meta['image_archive_sha256'], image_platform='linux/' + args.arch,
                     source_commit=lock['source_commit'], installer_commit=args.installer_commit)
        plugin_catalog.check_entry(entry)
        additions.append(entry)
    require(additions, 'empty release')
    for store in ('classic', 'containerd'):
        filename = 'catalog-linux-' + args.arch + ('-containerd' if store == 'containerd' else '') + '.json'
        baseline = plugin_catalog.load_verified(ROOT / 'plugins' / filename, args.trust_root)
        require(baseline['target_platform'] == 'linux/' + args.arch and baseline.get('image_store', 'classic') == store,
                'wrong baseline')
        require({entry['id'] for entry in baseline['plugins']} == BASE, 'unexpected baseline IDs')
        for entry in baseline['plugins']:
            path = args.images / plugin_bundle._release_image_name(entry['id'], args.arch)
            require(digest(path) == entry['image_archive_sha256'], 'baseline archive digest mismatch')
        require(now > baseline['published_at'], 'non-monotonic catalog')
        baseline.update(version='1.4.0', release_tag=TAG, published_at=now, agent_sha256=digest(agent))
        for entry in additions:
            item = dict(entry)
            if store == 'containerd':
                item['image_id'] = lock['connectors'][item['id']]['images'][args.arch]['manifest_id']
            baseline['plugins'].append(item)
        previous = plugin_catalog.load_verified(ROOT / 'plugins' / 'connectors' / filename, args.trust_root)
        require(previous['release_tag'] == 'plugin-connectors-v1.0.0' and now > previous['published_at'],
                'unexpected prior signed catalog')
        require(len(baseline['plugins']) == len(previous['plugins']) == 51, 'unexpected connector count')
        for entry, old in zip(baseline['plugins'], previous['plugins']):
            checked = dict(entry)
            if checked['id'] not in BASE:
                checked['installer_commit'] = old['installer_commit']
            require(checked == old, 'maintenance release changed plugin settings or archive')
        plugin_catalog.validate_catalog_bundle(baseline)
        (args.out / filename).write_text(json.dumps(baseline, sort_keys=True, indent=2, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arch', required=True, choices=ARCHES)
    parser.add_argument('--installer-commit', required=True)
    for key in ('source', 'images', 'out', 'trust-root'):
        parser.add_argument('--' + key, type=Path, required=True)
    build(parser.parse_args())
