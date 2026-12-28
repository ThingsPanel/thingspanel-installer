"""Draft-only release staging; never signs, publishes, creates releases, deletes assets or writes Pages."""
import argparse
import json
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode

import replace_modbus_v103_catalog as cat

REPO = 'ThingsPanel/thingspanel-installer'


def gh_json(*args):
    return json.loads(subprocess.check_output(['gh', 'api', *args]))


def asset_inventory(release_id):
    pages = gh_json('--paginate', '--slurp', f'repos/{REPO}/releases/{release_id}/assets?per_page=100')
    assets = [row for page in pages for row in page]
    cat.require(len(assets) == len({row['name'] for row in assets}), 'duplicate remote asset name')
    return {row['name']: row for row in assets}


def validate_release(raw, release_id, tag, revision, draft):
    cat.require(str(raw.get('id')) == release_id and raw.get('tag_name') == tag and
                raw.get('target_commitish') == revision and raw.get('draft') is draft,
                'release ID/tag/target/draft mismatch')
    endpoint = f'https://uploads.github.com/repos/{REPO}/releases/{release_id}/assets{{?name,label}}'
    cat.require(raw.get('upload_url') == endpoint, 'unexpected upload endpoint')
    return endpoint.removesuffix('{?name,label}')


def release(release_id, tag, revision, draft):
    cat.require(re.fullmatch('[1-9][0-9]{0,18}', release_id), 'exact numeric release ID required')
    cat.require(cat.hex40(revision), 'exact reviewed revision required')
    return validate_release(gh_json(f'repos/{REPO}/releases/{release_id}'), release_id, tag, revision, draft)


def matches(remote, expected, complete):
    cat.require(set(remote) <= set(expected), 'unexpected remote asset')
    if complete:
        cat.require(set(remote) == set(expected), 'incomplete remote inventory')
    for name, row in remote.items():
        pin = expected[name]
        cat.require(row.get('digest') == 'sha256:' + pin['sha256'] and row.get('size') == pin['size'] and
                    row.get('state') == 'uploaded' and type(row.get('id')) is int and row['id'] > 0,
                    'conflicting remote asset: ' + name)
    return remote


def candidates(lock):
    return {item['release_asset']: {'sha256': item['image_archive_sha256'],
                                    'size': item['image_archive_size']}
            for item in cat.candidate_pins(lock).values()}


def previous(lock):
    old = str(cat.OLD_RELEASE_ID)
    release(old, cat.OLD_TAG, cat.OLD_RELEASE_TARGET, False)
    return matches(asset_inventory(old), lock['previous_assets'], True)


def download(row, path, pin):
    cat.require(not path.exists() and not path.is_symlink(), 'download destination exists')
    with path.open('xb') as stream:
        subprocess.run(['gh', 'api', f'repos/{REPO}/releases/assets/{row["id"]}',
                        '-H', 'Accept: application/octet-stream'], stdout=stream, check=True)
    cat.verify_asset(path, pin)


def prepare(lock, bases, draft, revision, images, out):
    old = previous(lock)
    release(draft, cat.TAG, revision, True)
    new = candidates(lock)
    current = matches(asset_inventory(draft), new, True)
    cat.safe_output(images)
    cat.safe_output(out, images)
    images.mkdir()
    for name, pin in sorted(lock['previous_assets'].items()):
        if name in new:
            download(current[name], images / name, new[name])
        elif name.endswith('.tar') or name.startswith('tp-agent-linux-'):
            download(old[name], images / name, pin)
    meta = cat.verify_inputs(lock, bases, images)
    catalogs = cat.planned_catalogs(lock, bases, meta, revision, int(time.time()))
    cat.write_unsigned(out, catalogs, images)
    cat.verify_unsigned(out, lock, bases, meta, revision)
    release(draft, cat.TAG, revision, True)
    matches(asset_inventory(draft), new, True)
    print('PASS exact two authorized draft inputs; old 188 archives and two Agents verified; four unsigned catalogs')


def collect(lock, bases, images, out, revision, trust):
    meta = cat.verify_inputs(lock, bases, images)
    cat.verify_unsigned(out, lock, bases, meta, revision, trust)
    assets = {}
    for directory in (images, out):
        for path in directory.iterdir():
            cat.regular(path)
            cat.require(path.name not in assets, 'duplicate local asset')
            assets[path.name] = {'sha256': cat.digest(path), 'size': path.stat().st_size, 'path': path}
    cat.require(len(assets) == cat.PREVIOUS_ASSET_COUNT, 'expected exact 200 assets')
    return assets


def upload(draft, revision, assets):
    endpoint = release(draft, cat.TAG, revision, True)
    old = matches(asset_inventory(draft), assets, False)
    cat.require({cat.candidate_name(a) for a in cat.ARCHES} <= set(old), 'two originally reviewed draft archives missing')
    for name, pin in sorted(assets.items()):
        if name in old:
            continue
        # Never overwrite. Verify the target has not become public before each write.
        release(draft, cat.TAG, revision, True)
        response = gh_json('-X', 'POST', endpoint + '?' + urlencode({'name': name}),
                           '-H', 'Content-Type: application/octet-stream', '--input', str(pin['path']))
        cat.require(response.get('name') == name, 'uploaded asset name mismatch')
        matches({name: response}, {name: pin}, True)
    release(draft, cat.TAG, revision, True)
    matches(asset_inventory(draft), assets, True)
    print('PASS unpublished authorized draft: four signed catalogs, 190 exact archives, two Agents, 200 exact assets only')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('phase', choices=('prepare', 'verify-unsigned', 'verify-signed', 'stage'))
    p.add_argument('--trust-root', required=True, type=Path)
    p.add_argument('--revision', required=True)
    p.add_argument('--images', type=Path)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--authorized-tag')
    p.add_argument('--draft')
    a = p.parse_args()
    lock = cat.load_lock(cat.LOCK)
    bases = cat.load_baselines(lock, a.trust_root)
    if a.phase in ('verify-unsigned', 'verify-signed'):
        # The read-only signing job receives the exact unsigned artifact from the
        # independent prepare job; rebuild expected bytes from the reviewed lock
        # rather than needing release write permission or transferring all images.
        pins = cat.candidate_pins(lock)
        cat.verify_unsigned(a.out, lock, bases, pins, a.revision,
                            a.trust_root if a.phase == 'verify-signed' else None)
        print('PASS exact four reviewed catalog bytes' + (' and signatures' if a.phase == 'verify-signed' else ''))
        return
    cat.require(a.authorized_tag == cat.TAG and a.images and a.draft, 'explicit authorized draft tag/ID and image directory required')
    if a.phase == 'prepare':
        prepare(lock, bases, a.draft, a.revision, a.images, a.out)
    else:
        previous(lock)
        upload(a.draft, a.revision, collect(lock, bases, a.images, a.out, a.revision, a.trust_root))


if __name__ == '__main__':
    main()
