"""Read verified release inputs or attach four envelopes to one existing draft only."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys

from review_connector_pair import verify_derivation, TAG, digest, prepare, require, reviewed

REPO = 'ThingsPanel/thingspanel-installer'
API = 'repos/' + REPO + '/releases/'
PINNED = {
    "abb-comli-image-linux-amd64.tar": 989333575,
    "abb-comli-image-linux-arm64.tar": 989333744,
    "actility-thingpark-image-linux-amd64.tar": 989334838,
    "actility-thingpark-image-linux-arm64.tar": 989335039
}


def api(path):
    return json.loads(subprocess.check_output(['gh', 'api', path]))


def validate_releases(lock, old, draft, revision=None):
    require(old['id'] == 504965385 and old['tag_name'] == 'plugin-connectors-v1.0.21'
            and not old['draft'] and not old['prerelease'], 'previous release changed')
    require(len(old['assets']) == len(lock['originals']) == 210, 'baseline asset count changed')
    for asset in old['assets']:
        require(asset['state'] == 'uploaded' and all(asset[k] == v for k, v in lock['originals'][asset['name']].items()),
                'retained asset mismatch')
    require(draft['draft'] is True and draft['prerelease'] is True and draft['id'] == 507548392
            and draft['target_commitish'] == (revision or lock['source']) and draft['tag_name'] == TAG, 'not the isolated draft')
    got = {a['name']: a for a in draft['assets']}
    require(len(got) == len(draft['assets']) and all(a['state'] == 'uploaded' for a in draft['assets']), 'ambiguous draft')
    allowed = set(PINNED) | set(lock['catalogs']) | {n + '.sig' for n in lock['catalogs']}
    require(set(PINNED) <= set(got) <= allowed, 'unexpected draft contents')
    for arch in ['amd64', 'arm64']:
        for p in lock['catalogs'][f'catalog-linux-{arch}.json']['additions']:
            name = p['id'] + '-image-linux-' + arch + '.tar'
            asset = got[name]
            require(asset['id'] == PINNED[name] and asset['digest'] == 'sha256:' + p['image_archive_sha256']
                    and asset['size'] == p['image_archive_size'], 'draft archive drift')
    return got


def fetch(lock):
    revision = None
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        revision = os.environ['GITHUB_SHA']
        require(api('repos/' + REPO + '/commits/main')['sha'] == revision, 'main advanced')
    return validate_releases(lock, api(API + '504965385'), api(API + '507548392'), revision)


def main(mode):
    lock = reviewed()
    got = fetch(lock)
    require(set(got) == set(PINNED), 'draft already staged or incomplete, re-review before continuing')
    out = Path('out')
    stock = Path('stock')
    stock.mkdir()
    for name, asset_id in PINNED.items():
        with (stock / name).open('xb') as f:
            subprocess.run(['gh', 'api', API + 'assets/' + str(asset_id), '-H', 'Accept: application/octet-stream'],
                           stdout=f, check=True)
    originals = Path('originals')
    originals.mkdir()
    for name, asset_id in {
        'abb-comli-image-linux-amd64.tar': 989132356,
        'abb-comli-image-linux-arm64.tar': 989132634,
        'actility-thingpark-image-linux-amd64.tar': 989132913,
        'actility-thingpark-image-linux-arm64.tar': 989133977,
    }.items():
        with (originals / name).open('xb') as f:
            subprocess.run(['gh', 'api', API + 'assets/' + str(asset_id), '-H', 'Accept: application/octet-stream'],
                           stdout=f, check=True)
    verify_derivation(originals, stock)
    prepare(out, stock)
    if mode == 'verify':
        return
    require(mode == 'stage', 'invalid operation')
    signatures = json.loads(os.environ['SIGNATURES'])
    require(set(signatures) == set(lock['catalogs']), 'signature set mismatch')
    files = {}
    for name, sig in signatures.items():
        path = out / name
        signature = out / (name + '.sig')
        signature.write_bytes(base64.b64decode(sig, validate=True))
        subprocess.run(['openssl', 'dgst', '-sha256', '-verify', out / 'trust.pem',
                        '-signature', signature, path], check=True)
        for item in (path, signature):
            files[item.name] = 'sha256:' + digest(item.read_bytes())
    for name, sha in sorted(files.items()):
        got = fetch(lock)
        require(name not in got and all(got[k]['digest'] == files[k] for k in set(got) - set(PINNED)), 'draft changed')
        subprocess.run(['gh', 'api', '--method', 'POST', '-H', 'Content-Type: application/octet-stream',
                        '--input', out / name, '--silent',
                        'https://uploads.github.com/repos/' + REPO + '/releases/507548392/assets?name=' + name], check=True)
        require(fetch(lock)[name]['digest'] == sha, 'asset readback failed')
    got = fetch(lock)
    require(len(got) == 12 and all(got[n]['digest'] == h for n, h in files.items()), 'final draft drift')
    print('Draft only. No publication or activation.')


if __name__ == '__main__':
    main(sys.argv[1])
