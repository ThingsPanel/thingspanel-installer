"""Prepare exactly one unsigned Modbus replacement against the verified v1.0.4 baseline.

No signing keys, build/rebuild, network, release mutation or live Pages writes.
Inputs are the immutable previous release assets plus two independently built,
tested and reviewed candidate archives; the lock must pin their exact bytes.
"""
import argparse
import copy
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time

from build_connector_catalog import ARCHES, digest, image_metadata, require
import plugin_bundle
import plugin_catalog

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / 'packaging/modbus-v103-replacement-lock.json'
BASELINE = ROOT / 'plugins/connectors'
OLD_TAG = 'plugin-connectors-v1.0.4'
OLD_VERSION = '1.6.0'
TAG = 'plugin-connectors-v1.0.5'
VERSION = '1.6.1'
OLD_RELEASE_ID = 500216035
OLD_RELEASE_TARGET = '12144f4159e924d0c5fb93964c3bded80d341a99'
TRUST = '2e6b4e5f748a6145ebadf228471da257c578cff498fb0a6ea7b899eed1aeb7f3'
PLUGIN = {
    'id': 'modbus', 'repository': 'ThingsPanel/modbus-protocol-plugin',
    'previous_version': '1.0.2',
    'previous_source_commit': 'bc604b09f31aaeb49a4fe587094c11886f64614b',
    'version': '1.0.3',
    'source_commit': '2560f280092d5331394ffb235a2736a0e50304d2',
}
STORES = ('classic', 'containerd')
ENTRYPOINT = '/app/tp-plugin-modbus'
PLUGIN_COUNT = 95
PREVIOUS_ASSET_COUNT = 200
IMAGE_INPUT_COUNT = 192  # 190 archives, two existing Agent binaries


def hex64(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def hex40(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{40}', value) is not None


def image_id(value):
    return isinstance(value, str) and re.fullmatch('sha256:[0-9a-f]{64}', value) is not None


def regular(path):
    require(path.is_file() and not path.is_symlink(), 'missing/unsafe file: ' + path.name)


def directory(path):
    require(path.is_dir() and not path.is_symlink(), 'missing/unsafe directory: ' + path.name)


def catalog_name(arch, store):
    return f'catalog-linux-{arch}' + ('-containerd' if store == 'containerd' else '') + '.json'


def candidate_name(arch):
    return plugin_bundle._release_image_name(PLUGIN['id'], arch)


def verify_asset(path, record):
    regular(path)
    require(path.stat().st_size == record['size'] and digest(path) == record['sha256'],
            'asset bytes differ from reviewed digest/size: ' + path.name)


def load_lock(path):
    regular(path)
    lock = json.loads(path.read_text())
    require(lock['schema'] == 'tp819-modbus-single-replacement-lock-v1' and
            lock['previous_release_id'] == OLD_RELEASE_ID and
            lock['previous_release_target'] == OLD_RELEASE_TARGET and
            lock['previous_tag'] == OLD_TAG and lock['previous_version'] == OLD_VERSION and
            lock['release_tag'] == TAG and lock['catalog_version'] == VERSION and
            lock['stock_public_root_sha256'] == TRUST and lock['plugin'] == PLUGIN,
            'wrong reviewed release or plugin identity')
    require(set(lock['baselines']) == {f'linux/{a}/{s}' for a in ARCHES for s in STORES},
            'exact four baseline variants required')
    for reference in lock['baselines'].values():
        require(set(reference) == {'catalog_sha256', 'signature_sha256', 'agent_sha256'} and
                all(hex64(x) for x in reference.values()), 'invalid baseline pins')
    assets = lock['previous_assets']
    require(isinstance(assets, dict) and len(assets) == PREVIOUS_ASSET_COUNT,
            'wrong previous release asset inventory')
    for name, record in assets.items():
        require(re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]{0,127}', name) and
                set(record) == {'sha256', 'size'} and hex64(record['sha256']) and
                type(record['size']) is int and record['size'] > 0, 'invalid prior asset pin')
    require(isinstance(lock['candidate_images'], dict) and hex64(lock['review_receipt_sha256']),
            'invalid candidate image pins or aggregate review receipt SHA')
    return lock


def candidate_pins(lock):
    """A maintainer must record both independently validated artifact receipts.

    A build cannot proceed until both exact reviewed artifacts and acceptance
    receipts are pinned; it does not authenticate external runs offline.
    """
    images = lock['candidate_images']
    require(set(images) == set(ARCHES), 'reviewed candidate archives missing for one or both architectures')
    for arch, item in images.items():
        expected = {
            'source_commit', 'release_asset', 'repo_tag', 'image_id', 'manifest_id',
            'image_archive_sha256', 'image_archive_size', 'artifact',
        }
        require(set(item) == expected and item['source_commit'] == PLUGIN['source_commit'] and
                item['release_asset'] == candidate_name(arch) and image_id(item['image_id']) and
                image_id(item['manifest_id']) and item['image_id'] != item['manifest_id'] and
                hex64(item['image_archive_sha256']) and type(item['image_archive_size']) is int and
                0 < item['image_archive_size'] <= 512 << 20, 'invalid reviewed candidate pin: ' + arch)
        require(isinstance(item['repo_tag'], str) and re.fullmatch(
            r'[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,199}', item['repo_tag']) and
            'modbus' in item['repo_tag'], 'invalid reviewed candidate repo tag')
        # Receipt metadata is an immutable review reference, not an assertion
        # that offline byte verification itself authenticates the external run.
        receipt = item['artifact']
        require(isinstance(receipt, dict) and set(receipt) == {
            'repository', 'workflow_path', 'run_id', 'run_attempt', 'head_sha', 'name',
            'id', 'zip_sha256', 'metadata_sha256', 'acceptance',
        } and receipt['repository'] in (
            'ThingsPanel/thingspanel-installer', PLUGIN['repository']) and
            isinstance(receipt['workflow_path'], str) and re.fullmatch(
                r'\.github/workflows/[A-Za-z0-9_.-]+\.ya?ml', receipt['workflow_path']) and
            type(receipt['run_id']) is int and receipt['run_id'] > 0 and
            type(receipt['run_attempt']) is int and receipt['run_attempt'] > 0 and
            hex40(receipt['head_sha']) and isinstance(receipt['name'], str) and
            re.fullmatch(r'[A-Za-z0-9_.-]{1,200}', receipt['name']) and
            type(receipt['id']) is int and receipt['id'] > 0 and
            hex64(receipt['zip_sha256']) and hex64(receipt['metadata_sha256']),
            'missing reviewed candidate artifact receipt: ' + arch)
        proof = receipt['acceptance']
        require(isinstance(proof, dict) and set(proof) == {'id', 'name', 'zip_sha256', 'sha256'} and
                type(proof['id']) is int and proof['id'] > 0 and
                isinstance(proof['name'], str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,200}', proof['name']) and
                hex64(proof['zip_sha256']) and hex64(proof['sha256']),
                'missing reviewed acceptance artifact receipt: ' + arch)
    return images


def validate_baseline_structure(lock, bases):
    """Check all four variants agree and enumerate the exact old 200 assets."""
    require(set(bases) == {(a, s) for a in ARCHES for s in STORES}, 'exact four baseline catalogs required')
    expected = set()
    ordered_ids = None
    published = None
    expires = None
    for arch in ARCHES:
        classic = None
        for store in STORES:
            catalog = bases[(arch, store)]
            fname = catalog_name(arch, store)
            expected.update((fname, fname + '.sig'))
            ref = lock['baselines'][f'linux/{arch}/{store}']
            require(catalog['schema'] == plugin_catalog.SCHEMA and
                    catalog['release_tag'] == OLD_TAG and catalog['version'] == OLD_VERSION and
                    catalog['target_platform'] == 'linux/' + arch and
                    catalog.get('image_store', 'classic') == store and
                    catalog['agent_sha256'] == ref['agent_sha256'], 'wrong verified baseline: ' + fname)
            for key, keyref in ((fname, 'catalog_sha256'), (fname + '.sig', 'signature_sha256')):
                require(lock['previous_assets'][key]['sha256'] == ref[keyref],
                        'previous release catalog pin mismatch: ' + key)
            require(type(catalog['published_at']) is int and type(catalog['expires_at']) is int and
                    catalog['published_at'] < catalog['expires_at'], 'invalid baseline validity window')
            if published is None:
                published, expires = catalog['published_at'], catalog['expires_at']
            else:
                require((published, expires) == (catalog['published_at'], catalog['expires_at']),
                        'baseline validity window disagreement')
            ids = [entry['id'] for entry in catalog['plugins']]
            require(len(ids) == len(set(ids)) == PLUGIN_COUNT and ids.count(PLUGIN['id']) == 1,
                    'wrong baseline plugin count, duplicate ID or missing Modbus')
            require(ordered_ids is None or ordered_ids == ids, 'baseline plugin ID/order disagreement')
            ordered_ids = ids
            agent = f'tp-agent-linux-{arch}'
            expected.add(agent)
            require(lock['previous_assets'][agent]['sha256'] == catalog['agent_sha256'],
                    'previous Agent pin mismatch')
            # Classic/containerd entries must have the same archive/runtime
            # contract; only their immutable image IDs differ.
            identities = []
            for entry in catalog['plugins']:
                plugin_catalog.check_entry(entry)
                require(image_id(entry['image_id']), 'invalid baseline image ID')
                record_name = plugin_bundle._release_image_name(entry['id'], arch)
                expected.add(record_name)
                record = lock['previous_assets'][record_name]
                require(record['sha256'] == entry['image_archive_sha256'] and
                        ('image_archive_size' not in entry or record['size'] == entry['image_archive_size']),
                        'previous archive pin mismatch: ' + record_name)
                if entry['id'] == PLUGIN['id']:
                    require(entry['version'] == PLUGIN['previous_version'] and
                            entry['source_commit'] == PLUGIN['previous_source_commit'] and
                            entry['entrypoint'] == ENTRYPOINT and entry['kind'] == 'service' and
                            entry['platform']['service_identifier'] == 'MODBUS',
                            'unexpected old Modbus runtime or source')
                identities.append({key: value for key, value in entry.items() if key != 'image_id'})
            plugin_catalog.validate_catalog_bundle(catalog)
            require(classic is None or identities == classic, 'classic/containerd baseline differs beyond image IDs')
            if classic is None:
                classic = identities
    require(len(expected) == PREVIOUS_ASSET_COUNT and set(lock['previous_assets']) == expected,
            'previous release asset inventory does not exactly match four catalogs')


def load_baselines(lock, trust, baseline_dir=BASELINE):
    """Use only the repository's official signature verification path."""
    regular(trust)
    require(digest(trust) == TRUST, 'wrong production public trust root')
    directory(baseline_dir)
    bases = {}
    for arch in ARCHES:
        for store in STORES:
            name = catalog_name(arch, store)
            path = baseline_dir / name
            verify_asset(path, lock['previous_assets'][name])
            verify_asset(Path(str(path) + '.sig'), lock['previous_assets'][name + '.sig'])
            # Reads and validates original signature; no signer/key access.
            bases[(arch, store)] = plugin_catalog.load_verified(path, trust)
    validate_baseline_structure(lock, bases)
    return bases


def verify_inputs(lock, bases, images):
    """Require 188 preserved archives + two new artifacts + two original Agents."""
    pins = candidate_pins(lock)
    directory(images)
    names = {p.name for p in images.iterdir()}
    expected = {name for name in lock['previous_assets']
                if name.endswith('.tar') or name.startswith('tp-agent-linux-')}
    require(len(names) == len(expected) == IMAGE_INPUT_COUNT and names == expected,
            'require the exact 190 archive and two Agent input filenames')
    metadata = {}
    for name in sorted(expected):
        arch = next((a for a in ARCHES if name == candidate_name(a)), None)
        path = images / name
        if arch is None:
            verify_asset(path, lock['previous_assets'][name])
            continue
        pin = pins[arch]
        verify_asset(path, {'sha256': pin['image_archive_sha256'], 'size': pin['image_archive_size']})
        meta = image_metadata(path, arch, PLUGIN['id'], entrypoint=ENTRYPOINT, repo_tag=pin['repo_tag'],
                              managed_repositories=True)
        require(all(meta[k] == pin[k] for k in (
            'image_id', 'manifest_id', 'image_archive_sha256', 'image_archive_size')),
            'candidate archive differs from reviewed metadata: ' + arch)
        old = [p for p in bases[(arch, 'classic')]['plugins'] if p['id'] == PLUGIN['id']][0]
        old_containerd = [p for p in bases[(arch, 'containerd')]['plugins'] if p['id'] == PLUGIN['id']][0]
        require(meta['image_archive_sha256'] != old['image_archive_sha256'] and
                meta['image_id'] != old['image_id'] and meta['manifest_id'] != old_containerd['image_id'],
                'candidate reuses old Modbus image/archive: ' + arch)
        metadata[arch] = meta
    require(set(metadata) == set(ARCHES), 'missing candidate archives')
    return metadata


def planned_catalogs(lock, bases, metadata, revision, now):
    """Only update the reviewed Modbus entry and the catalog version envelope."""
    require(hex40(revision), 'installer revision must be exact')
    require(type(now) is int, 'invalid publication timestamp')
    validate_baseline_structure(lock, bases)
    pins = candidate_pins(lock)
    require(set(metadata) == set(ARCHES), 'missing candidate metadata')
    out = {}
    for arch in ARCHES:
        meta = metadata[arch]
        require(all(meta[key] == pins[arch][key] for key in (
            'image_id', 'manifest_id', 'image_archive_sha256', 'image_archive_size')),
            'unreviewed candidate metadata')
        for store in STORES:
            old = bases[(arch, store)]
            require(old['published_at'] < now < old['expires_at'], 'nonmonotonic or expired publication time')
            catalog = copy.deepcopy(old)
            existing = next(entry for entry in catalog['plugins'] if entry['id'] == PLUGIN['id'])
            classic_id = meta['image_id'] if store == 'classic' else meta['manifest_id']
            require(existing['image_id'] != classic_id and
                    existing['image_archive_sha256'] != meta['image_archive_sha256'],
                    'candidate did not replace the old image')
            existing.update(version=PLUGIN['version'], source_commit=PLUGIN['source_commit'],
                            installer_commit=revision, image_id=classic_id,
                            image_archive_sha256=meta['image_archive_sha256'],
                            image_archive_size=meta['image_archive_size'])
            catalog.update(release_tag=TAG, version=VERSION, published_at=now)
            # Deep equality (including order) on every unrelated plugin and all
            # unchanged envelope data. For the Modbus entry, assert that no
            # runtime/credential/network configuration field has changed.
            changed = {'version', 'source_commit', 'installer_commit', 'image_id',
                       'image_archive_sha256', 'image_archive_size'}
            prior = next(entry for entry in old['plugins'] if entry['id'] == PLUGIN['id'])
            require([p for p in catalog['plugins'] if p['id'] != PLUGIN['id']] ==
                    [p for p in old['plugins'] if p['id'] != PLUGIN['id']] and
                    [p['id'] for p in catalog['plugins']] == [p['id'] for p in old['plugins']] and
                    {k: v for k, v in existing.items() if k not in changed} ==
                    {k: v for k, v in prior.items() if k not in changed} and
                    {k: v for k, v in catalog.items() if k not in ('plugins', 'release_tag', 'version', 'published_at')} ==
                    {k: v for k, v in old.items() if k not in ('plugins', 'release_tag', 'version', 'published_at')},
                    'replacement unexpectedly changed retained data')
            plugin_catalog.check_entry(existing)
            plugin_catalog.validate_catalog_bundle(catalog)
            out[(arch, store)] = catalog
    return out


def render(catalog):
    return (json.dumps(catalog, sort_keys=True, indent=2, ensure_ascii=False) + '\n').encode()


def safe_output(out, images=None):
    """Never write to an existing directory, plugins/Pages, or an input tree."""
    resolved = out.resolve()
    require(not out.exists() and not out.is_symlink(), 'output must be a fresh independent directory')
    require(resolved != ROOT and not resolved.is_relative_to(ROOT / 'plugins'),
            'refuse writes to repository plugin catalogs/Pages')
    if images is not None:
        require(not resolved.is_relative_to(images.resolve()), 'refuse writes into input images')
    directory(out.parent)


def write_unsigned(out, catalogs, images=None):
    safe_output(out, images)
    tmp = Path(tempfile.mkdtemp(prefix='modbus-replacement-', dir=out.parent))
    try:
        for (arch, store), catalog in catalogs.items():
            (tmp / catalog_name(arch, store)).write_bytes(render(catalog))
        require(len(list(tmp.iterdir())) == 4, 'wrong unsigned catalog count')
        require(not out.exists() and not out.is_symlink(), 'output appeared during build')
        os.rename(tmp, out)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def verify_unsigned(out, lock, bases, metadata, revision, trust=None):
    directory(out)
    names = {catalog_name(a, s) for a in ARCHES for s in STORES}
    if trust is not None:
        names |= {name + '.sig' for name in names}
    require({p.name for p in out.iterdir()} == names,
            'expected four unsigned catalogs only' if trust is None else 'expected four catalogs and four signatures only')
    first = out / catalog_name(ARCHES[0], STORES[0])
    regular(first)
    now = json.loads(first.read_text())['published_at']
    expected = planned_catalogs(lock, bases, metadata, revision, now)
    for (arch, store), catalog in expected.items():
        path = out / catalog_name(arch, store)
        regular(path)
        require(path.read_bytes() == render(catalog), 'unsigned catalog bytes differ: ' + path.name)
        if trust is not None:
            regular(Path(str(path) + '.sig'))
            require(plugin_catalog.load_verified(path, trust) == catalog, 'signed catalog differs: ' + path.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=('check-baseline', 'build', 'verify-unsigned'))
    parser.add_argument('--lock', type=Path, default=LOCK)
    parser.add_argument('--trust-root', type=Path, required=True)
    parser.add_argument('--images', type=Path)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--revision')
    args = parser.parse_args()
    lock = load_lock(args.lock)
    bases = load_baselines(lock, args.trust_root)
    if args.phase == 'check-baseline':
        print('PASS exact official v1.0.4 signature/inventory pins: four 95-entry catalogs and 200 prior asset metadata; no candidate/signing')
        return
    if not (args.images and args.out and args.revision):
        parser.error('build/verify require --images, --out and --revision')
    if args.phase == 'build':
        safe_output(args.out, args.images)
    metadata = verify_inputs(lock, bases, args.images)
    if args.phase == 'build':
        catalogs = planned_catalogs(lock, bases, metadata, args.revision, int(time.time()))
        write_unsigned(args.out, catalogs, args.images)
    verify_unsigned(args.out, lock, bases, metadata, args.revision)
    print('PASS only Modbus replacement in four verified 95-entry catalogs, 94 entries each retained exactly, 188 archives and two Agents retained; unsigned only')


if __name__ == '__main__':
    main()
