"""Rebuild exactly the reviewed 18 services without registering additional IDs."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time

from build_connector_catalog import ARCHES, asset, digest, image_metadata, require
from build_incremental_connector_catalog import source_location
import plugin_bundle
import plugin_catalog

ROOT = Path(__file__).resolve().parents[1]
OLD = 'plugin-connectors-v1.0.2'
TAG = 'plugin-connectors-v1.0.3'


def sources():
    plan = json.loads((ROOT / 'packaging/apache-connectors.json').read_text())
    previous = json.loads((ROOT / 'packaging/mihome-release.json').read_text())
    require(plan['release_tag'] == TAG and plan['previous_tag'] == previous['release_tag'] == OLD, 'wrong release')
    items = plan['connectors']
    require(len(items) == 18 and items.keys() == previous['connectors'].keys(), 'unexpected connector set')
    for name, item in items.items():
        repo, subdir = source_location(name)
        require(item['repository'] == 'ThingsPanel/' + repo and item['source_path'] == subdir, name)
        require(re.fullmatch('[a-f0-9]{40}', item['source_commit']), 'invalid revision')
        prior = previous['connectors'][name]
        require(item['source_commit'] != prior['source_commit'] and
                item['template_sha256'] == prior['template_sha256'], 'unchanged source or modified template')
    return items


def checkout(items):
    for name, item in items.items():
        target = Path('repos') / source_location(name)[0]
        subprocess.run(['git', 'clone', '-q', 'https://github.com/' + item['repository'] + '.git', target], check=True)
        subprocess.run(['git', '-C', target, 'checkout', '-q', '--detach', item['source_commit']], check=True)
        src = target / item['source_path']
        require(digest(src / 'plugin-catalog-entry.example.json') == item['template_sha256'], name)
        require('Apache License' in (src / 'LICENSE').read_text()[:140] and (src / 'NOTICE').is_file(), name)


def replace(catalog, items, metadata, arch, suffix, revision, now):
    require(catalog['release_tag'] == OLD and catalog['target_platform'] == 'linux/' + arch, 'wrong baseline')
    require(catalog.get('image_store', 'classic') == ('containerd' if suffix else 'classic'), 'image store')
    ids = [entry['id'] for entry in catalog['plugins']]
    require(len(ids) == len(set(ids)) == 69 and items.keys() <= set(ids), 'missing or duplicate plugin')
    require(catalog['published_at'] < now < catalog['expires_at'], 'invalid publication time')
    for entry in catalog['plugins']:
        name = entry['id']
        if name not in items:
            continue
        meta = metadata[name]
        require(entry['version'] == '1.0.0' and entry['source_commit'] != items[name]['source_commit']
                and entry['image_archive_sha256'] != meta['image_archive_sha256'], 'stale service: ' + name)
        entry.update(version='1.0.1', installer_commit=revision, source_commit=items[name]['source_commit'],
                     image_archive_size=meta['image_archive_size'], image_archive_sha256=meta['image_archive_sha256'],
                     image_id=meta['manifest_id' if suffix else 'image_id'])
    catalog.update(version='1.5.1', release_tag=TAG, published_at=now)
    plugin_catalog.validate_catalog_bundle(catalog)


def build(items, trust, revision):
    require(re.fullmatch('[a-f0-9]{40}', revision), 'invalid installer revision')
    now = int(time.time())
    out = Path('out')
    out.mkdir(exist_ok=True)
    for arch in ARCHES:
        metadata = {name: image_metadata(Path('images') / asset(name, arch), arch, name) for name in items}
        for suffix in ('', '-containerd'):
            file = f'catalog-linux-{arch}{suffix}.json'
            cat = plugin_catalog.load_verified(ROOT / 'plugins/connectors' / file, trust)
            require(digest(Path('images') / ('tp-agent-linux-' + arch)) == cat['agent_sha256'], 'agent mismatch')
            replace(cat, items, metadata, arch, suffix, revision, now)
            for entry in cat['plugins']:
                path = Path('images') / plugin_bundle._release_image_name(entry['id'], arch)
                require(digest(path) == entry['image_archive_sha256'], 'wrong archive: ' + path.name)
            (out / file).write_text(json.dumps(cat, indent=2, sort_keys=True, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=['checkout', 'build'])
    parser.add_argument('--trust-root', type=Path)
    parser.add_argument('--revision')
    args = parser.parse_args()
    if args.phase == 'checkout':
        checkout(sources())
    else:
        build(sources(), args.trust_root, args.revision)
