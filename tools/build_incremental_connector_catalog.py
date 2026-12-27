"""Append independently pinned connectors to the verified production catalog; never sign locally."""
import argparse
import copy
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

from build_connector_catalog import ARCHES, asset, digest, entry_from_source, image_metadata, require
import plugin_catalog
import plugin_bundle

ROOT = Path(__file__).resolve().parents[1]


def source_location(name):
    require(re.fullmatch(r'[a-z0-9][a-z0-9-]{0,51}', name), 'invalid ID')
    return {'xiaomi': ('thingspanel-device-connector-xiaomi', 'service-connector'),
            'go2rtc': ('thingspanel-adapter-go2rtc', 'service-connector')}.get(name,
            ('thingspanel-plugin-' + name, '.'))


def prepare(args):
    connectors = {}
    for line in args.plan.read_text().splitlines():
        name, label, *_ = line.split('\t')
        require(re.fullmatch(r'[a-z0-9][a-z0-9-]{0,51}', name), 'invalid ID')
        require(name not in connectors, 'duplicate ID')
        repo_name, source_path = source_location(name)
        repo = args.repos / repo_name
        commit = subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD'], text=True).strip()
        require(not subprocess.check_output(['git', '-C', str(repo), 'status', '--porcelain'], text=True).strip(),
                f'uncommitted source: {name}')
        template = repo / source_path / 'plugin-catalog-entry.example.json'
        connectors[name] = dict(label=label, repository='ThingsPanel/' + repo_name, source_path=source_path,
                                source_commit=commit, template_sha256=digest(template),
                                images={a: image_metadata(args.images / asset(name, a), a, name) for a in ARCHES})
    require(len(connectors) == 18, 'expected all 18 reviewed connectors')
    args.lock.write_text(json.dumps(dict(release_tag='plugin-connectors-v1.0.2',
        previous_tag='plugin-connectors-v1.0.1', connectors=connectors), indent=2, ensure_ascii=False) + '\n')


def build(args):
    lock = json.loads(args.lock.read_text())
    require(lock['release_tag'] == 'plugin-connectors-v1.0.2' and lock['previous_tag'] == 'plugin-connectors-v1.0.1', 'wrong release')
    require(len(lock['connectors']) == 18, 'expected 18 additions')
    require(re.fullmatch('[a-f0-9]{40}', args.installer_commit), 'installer commit must be pinned')
    now = int(time.time())
    for arch in ARCHES:
        agent = args.images / ('tp-agent-linux-' + arch)
        additions = []
        for name, item in sorted(lock['connectors'].items()):
            repo_name, source_path = source_location(name)
            require(item['repository'] == 'ThingsPanel/' + repo_name and item['source_path'] == source_path and re.fullmatch('[a-f0-9]{40}', item['source_commit']), 'invalid source pin')
            repo = args.repos / repo_name
            require(subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD'], text=True).strip() == item['source_commit'], 'wrong source checkout')
            require(not subprocess.check_output(['git', '-C', str(repo), 'status', '--porcelain'], text=True).strip(), 'dirty source')
            # Reuse the production template constraints without weakening their safety contract.
            with tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp)
                target = source / 'connectors' / name
                target.mkdir(parents=True)
                (target / 'plugin-catalog-entry.example.json').write_bytes((repo / source_path / 'plugin-catalog-entry.example.json').read_bytes())
                entry = entry_from_source(source, name, item)
            meta = image_metadata(args.images / asset(name, arch), arch, name)
            require(meta == item['images'][arch], 'archive changed: ' + name)
            entry.update(image_id=meta['image_id'], image_archive_size=meta['image_archive_size'], image_archive_sha256=meta['image_archive_sha256'], image_platform='linux/' + arch, source_commit=item['source_commit'], installer_commit=args.installer_commit)
            plugin_catalog.check_entry(entry)
            additions.append(entry)
        for suffix in ('', '-containerd'):
            filename = f'catalog-linux-{arch}{suffix}.json'
            baseline = plugin_catalog.load_verified(ROOT / 'plugins/connectors' / filename, args.trust_root)
            require(baseline['release_tag'] == lock['previous_tag'] and len(baseline['plugins']) == 51, 'unexpected production baseline')
            require(baseline['agent_sha256'] == digest(agent), 'existing Agent changed')
            require(now > baseline['published_at'], 'non-monotonic publication')
            old = copy.deepcopy(baseline['plugins'])
            ids = {entry['id'] for entry in old}
            require(not ids.intersection(lock['connectors']), 'would overwrite existing plugin')
            for entry in old:
                require(digest(args.images / plugin_bundle._release_image_name(entry['id'], arch)) == entry['image_archive_sha256'], 'existing image changed')
            for original in additions:
                entry = copy.deepcopy(original)
                if suffix:
                    entry['image_id'] = lock['connectors'][entry['id']]['images'][arch]['manifest_id']
                baseline['plugins'].append(entry)
            require(baseline['plugins'][:51] == old, 'existing plugins modified')
            baseline.update(version='1.5.0', release_tag=lock['release_tag'], published_at=now)
            plugin_catalog.validate_catalog_bundle(baseline)
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / filename).write_text(json.dumps(baseline, sort_keys=True, indent=2, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('prepare', 'build'))
    for key in ('plan', 'repos', 'images', 'lock', 'out', 'trust-root'):
        p.add_argument('--' + key, type=Path)
    p.add_argument('--installer-commit')
    args = p.parse_args()
    required = ('plan', 'repos', 'images', 'lock') if args.action == 'prepare' else ('repos', 'images', 'lock', 'out', 'trust_root', 'installer_commit')
    for field in required:
        p.error('missing --' + field.replace('_', '-')) if getattr(args, field) is None else None
    (prepare if args.action == 'prepare' else build)(args)
