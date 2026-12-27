"""Explicit, resumable release phases; never sign or overwrite conflicting assets."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import plugin_bundle
import plugin_catalog
from build_connector_catalog import require

ROOT = Path(__file__).resolve().parents[1]
REPO = 'ThingsPanel/thingspanel-installer'
TAG = 'plugin-connectors-v1.0.2'


def gh(*args):
    return subprocess.check_output(['gh', *args], text=True)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def collect(args):
    assets = {}
    expected_ids = None
    for arch in ('amd64', 'arm64'):
        for suffix in ('', '-containerd'):
            name = f'catalog-linux-{arch}{suffix}.json'
            path = args.signed / name
            cat = plugin_catalog.load_verified(path, args.trust_root)
            require(cat['release_tag'] == TAG and cat['target_platform'] == 'linux/' + arch, 'wrong catalog identity')
            require(cat.get('image_store', 'classic') == ('containerd' if suffix else 'classic'), 'wrong image store')
            require(len(cat['plugins']) == 69, 'expected 69 plugins')
            ids = {entry['id'] for entry in cat['plugins']}
            require(len(ids) == 69 and (expected_ids is None or ids == expected_ids), 'inconsistent plugin IDs')
            expected_ids = ids
            for entry in cat['plugins']:
                file = args.images / plugin_bundle._release_image_name(entry['id'], arch)
                require(sha(file) == entry['image_archive_sha256'] and (entry.get('image_archive_size') is None or file.stat().st_size == entry['image_archive_size']), 'wrong image: ' + file.name)
                assets[file.name] = file
            agent = args.signed / ('tp-agent-linux-' + arch)
            require(sha(agent) == cat['agent_sha256'], 'wrong Agent')
            for file in (path, Path(str(path) + '.sig'), agent):
                assets[file.name] = file
    require(len(assets) == 148, 'expected exactly 148 assets')
    return assets


def release():
    return json.loads(gh('release', 'view', TAG, '--repo', REPO, '--json', 'databaseId,isDraft,tagName'))


def remote_assets(info):
    pages = json.loads(gh('api', '--paginate', '--slurp', f'repos/{REPO}/releases/{info["databaseId"]}/assets?per_page=100'))
    rows = [row for page in pages for row in page]
    require(len({row['name'] for row in rows}) == len(rows), 'duplicate remote assets')
    return {row['name']: row for row in rows}


def verify_remote(assets, info, complete):
    remote = remote_assets(info)
    require(not set(remote).difference(assets), 'unexpected remote assets')
    for name, row in remote.items():
        require(row.get('digest') == 'sha256:' + sha(assets[name]) and row['size'] == assets[name].stat().st_size,
                'conflicting or unverifiable remote asset: ' + name)
    if complete:
        require(set(remote) == set(assets), 'release assets incomplete')
    return remote


def main(args):
    assets = collect(args)
    if args.phase == 'check':
        print('Verified 4 signed catalogs, 138 images and 2 Agents; 148 local assets.')
        return
    info = release()
    require(info['tagName'] == TAG, 'wrong release')
    if args.phase == 'upload':
        require(info['isDraft'], 'upload requires a draft release')
        existing = verify_remote(assets, info, False)
        for name, file in sorted(assets.items()):
            if name not in existing:
                gh('release', 'upload', TAG, '--repo', REPO, str(file))
        verify_remote(assets, release(), True)
        print('Draft verified: 148 immutable assets. No publication or activation performed.')
    elif args.phase == 'publish':
        verify_remote(assets, info, True)
        if info['isDraft']:
            gh('release', 'edit', TAG, '--repo', REPO, '--draft=false', '--latest=false')
        require(not release()['isDraft'], 'release still draft')
        print('Complete release published. Live catalog has not been activated.')
    elif args.phase == 'activate':
        require(not info['isDraft'], 'publish the complete release first')
        verify_remote(assets, info, True)
        # Verify anonymously accessible public catalog/Agent/image URLs, without downloading image bodies.
        import urllib.request
        for name in assets:
            url = f'https://github.com/{REPO}/releases/download/{TAG}/{name}'
            with urllib.request.urlopen(urllib.request.Request(url, method='HEAD'), timeout=60) as response:
                require(response.status == 200, 'public asset unavailable: ' + name)
        for name, file in assets.items():
            if name.startswith('catalog-'):
                shutil.copyfile(file, ROOT / 'plugins/connectors' / name)
        print('8 verified catalog files staged in plugins/connectors. Review, commit and push to activate hosting.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', choices=(TAG, 'plugin-connectors-v1.0.3'), default=TAG)
    parser.add_argument('phase', choices=('check', 'upload', 'publish', 'activate'))
    for field in ('signed', 'images', 'trust-root'):
        parser.add_argument('--' + field, required=True, type=Path)
    args = parser.parse_args()
    TAG = args.tag
    main(args)
