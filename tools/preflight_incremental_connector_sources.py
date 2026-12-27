"""Offline source-to-image preflight in detached local clones; no signing, source edits, or network."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

from build_incremental_connector_catalog import source_location
from build_connector_catalog import asset, digest, entry_from_source, image_metadata, require
import plugin_catalog


def command(argv, **kwargs):
    return subprocess.check_output(argv, text=True, stderr=subprocess.STDOUT, **kwargs).strip()


def app_digest(path):
    import hashlib
    apps = []
    with tarfile.open(path) as archive:
        index = json.load(archive.extractfile('index.json'))
        descriptor, = index['manifests']
        manifest = json.load(archive.extractfile('blobs/sha256/' + descriptor['digest'][7:]))
        for layer in manifest['layers']:
            with tarfile.open(fileobj=io.BytesIO(archive.extractfile('blobs/sha256/' + layer['digest'][7:]).read()), mode='r:*') as filesystem:
                for member in filesystem:
                    if member.name.lstrip('./') == 'app':
                        require(member.isfile(), 'app must be a regular file')
                        apps.append(hashlib.file_digest(filesystem.extractfile(member), 'sha256').hexdigest())
    require(len(apps) == 1, 'expected one /app in archive')
    return apps[0]


def main(args):
    args.out.mkdir(parents=True, exist_ok=True)
    snapshots = args.out / 'repos'
    snapshots.mkdir(exist_ok=True)
    env = dict(os.environ, GOPROXY='off', GOSUMDB='off', GOTOOLCHAIN='local', GOWORK='off', CGO_ENABLED='0', GOMAXPROCS='2', GIT_TERMINAL_PROMPT='0')
    names = [line.split('\t')[:2] for line in args.plan.read_text().splitlines()]
    require(len(names) == 18 and len({n for n, _ in names}) == 18, 'expected deduplicated 18-item plan')

    def check(pair):
        name, label = pair
        if name in args.skip:
            return name, dict(status='pending', reason='explicitly skipped until final merged source is ready')
        repo_name, source_path = source_location(name)
        original = args.repos / repo_name
        commit = command(['git', '-C', str(original), 'rev-parse', 'HEAD'])
        dirty = command(['git', '-C', str(original), 'status', '--porcelain']).splitlines()
        snapshot = snapshots / repo_name
        if not snapshot.exists():
            command(['git', 'clone', '--local', '--no-hardlinks', '--no-checkout', str(original), str(snapshot)], env=env)
            command(['git', '-C', str(snapshot), 'checkout', '--detach', commit], env=env)
        require(command(['git', '-C', str(snapshot), 'rev-parse', 'HEAD']) == commit, 'stale snapshot: ' + name)
        require(not command(['git', '-C', str(snapshot), 'status', '--porcelain']), 'dirty detached snapshot')
        source = snapshot / source_path
        template = source / 'plugin-catalog-entry.example.json'
        item = dict(label=label, repository='ThingsPanel/' + repo_name, source_path=source_path, source_commit=commit,
                    template_sha256=digest(template), images={})
        with tempfile.TemporaryDirectory() as tmp:
            staged = Path(tmp)
            target = staged / 'connectors' / name
            target.mkdir(parents=True)
            shutil.copyfile(template, target / template.name)
            template_error = None
            try:
                entry = entry_from_source(staged, name, item)
            except ValueError as error:
                template_error = str(error)
                entry = json.loads(template.read_text())
        log = args.out / (name + '.log')
        with log.open('w') as stream:
            for arch in ('amd64', 'arm64'):
                archive = args.images / asset(name, arch)
                metadata = image_metadata(archive, arch, name)
                binary = args.out / (name + '-' + arch)
                subprocess.run(['go', 'build', '-mod=readonly', '-p', '2', '-buildvcs=false', '-trimpath', '-ldflags=-s -w', '-o', str(binary), '.'], cwd=source, env={**env, 'GOOS': 'linux', 'GOARCH': arch}, check=True, stdout=stream, stderr=subprocess.STDOUT, timeout=300)
                require(digest(binary) == app_digest(archive), 'source build differs from image /app: ' + name + '/' + arch)
                metadata['app_sha256'] = digest(binary)
                item['images'][arch] = metadata
                check_entry = dict(entry, image_id=metadata['image_id'], image_platform='linux/'+arch,
                    image_archive_size=metadata['image_archive_size'], image_archive_sha256=metadata['image_archive_sha256'])
                plugin_catalog.check_entry(check_entry)
            subprocess.run(['go', 'test', '-mod=readonly', '-p', '1', '-timeout', '120s', './...'], cwd=source, env=env, check=True, stdout=stream, stderr=subprocess.STDOUT, timeout=180)
        require(not command(['git', '-C', str(snapshot), 'status', '--porcelain']), 'preflight mutated snapshot')
        print(name + ': pinned source, both image binaries and offline tests passed; template ' + ('BLOCKED: ' + template_error if template_error else 'passed'), flush=True)
        result = dict(status='failed' if template_error else 'passed', original_dirty=dirty, image_validation='passed', offline_tests='passed', **item)
        if template_error:
            result['error'] = template_error
        return name, result

    results = {}
    def safe_check(pair):
        try:
            return check(pair)
        except Exception as error:
            return pair[0], dict(status='failed', error=str(error))
    with ThreadPoolExecutor(max_workers=3) as pool:
        results.update(pool.map(safe_check, names))
    report = dict(plan=str(args.plan), go_version=command(['go','version']), connectors=results,
        passed=sum(i['status']=='passed' for i in results.values()), skipped=sum(i['status']=='pending' for i in results.values()))
    (args.out / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False)+'\n')
    require(all(item['status'] != 'failed' for item in results.values()), 'preflight failed; inspect report.json and per-connector logs')
    print(json.dumps(dict(passed=report['passed'], skipped=report['skipped'])), flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('plan', 'repos', 'images', 'out'):
        p.add_argument('--'+name, type=lambda value: Path(value).resolve(), required=True)
    p.add_argument('--skip', nargs='*', default=['xiaomi'])
    main(p.parse_args())
