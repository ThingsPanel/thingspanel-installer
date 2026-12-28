"""Unsigned, synthetic 95-entry replacement fixtures. No signing key or remote service."""
import copy
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from build_connector_catalog import image_metadata
import plugin_bundle
import replace_modbus_v103_catalog as replace


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def image_digest(raw):
    return 'sha256:' + sha(raw)


def jbytes(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def synthetic_archive(path, arch, tag, entrypoint=replace.ENTRYPOINT):
    """Small dual Docker/OCI archive with content-addressed blobs."""
    layer = io.BytesIO()
    with tarfile.open(fileobj=layer, mode='w') as tar:
        raw = ('synthetic test build ' + arch).encode()
        info = tarfile.TarInfo('app/tp-plugin-modbus')
        info.size = len(raw)
        tar.addfile(info, io.BytesIO(raw))
    layer_bytes = layer.getvalue()
    config = jbytes({'architecture': arch, 'os': 'linux',
                     'config': {'User': '65534:65534', 'Entrypoint': [entrypoint]}})
    def desc(raw, media):
        return {'digest': image_digest(raw), 'size': len(raw), 'mediaType': media}
    layer_desc = desc(layer_bytes, 'application/vnd.oci.image.layer.v1.tar')
    config_desc = desc(config, 'application/vnd.oci.image.config.v1+json')
    manifest = jbytes({'schemaVersion': 2, 'config': config_desc, 'layers': [layer_desc]})
    index = {'schemaVersion': 2, 'manifests': [desc(manifest, 'application/vnd.oci.image.manifest.v1+json')]}
    def blob(raw):
        return 'blobs/sha256/' + sha(raw)
    files = {'index.json': jbytes(index), 'oci-layout': jbytes({'imageLayoutVersion': '1.0.0'}),
             'manifest.json': jbytes([{'Config': blob(config), 'RepoTags': [tag], 'Layers': [blob(layer_bytes)]}]),
             blob(config): config, blob(layer_bytes): layer_bytes, blob(manifest): manifest}
    with tarfile.open(path, mode='w') as tar:
        for name, raw in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))


class ReplacementFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='modbus-v103-synthetic-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.images = self.root / 'images'
        self.images.mkdir()
        self.out = self.root / 'unsigned'
        self.revision = '7' * 40
        self.now = 1001
        self.bases = {}
        self.lock = {
            'schema': 'tp819-modbus-single-replacement-lock-v1',
            'previous_release_id': replace.OLD_RELEASE_ID,
            'previous_release_target': replace.OLD_RELEASE_TARGET,
            'previous_tag': replace.OLD_TAG, 'previous_version': replace.OLD_VERSION,
            'release_tag': replace.TAG, 'catalog_version': replace.VERSION,
            'stock_public_root_sha256': replace.TRUST, 'plugin': copy.deepcopy(replace.PLUGIN),
            'baselines': {}, 'previous_assets': {}, 'candidate_images': {},
            'review_receipt_sha256': '8'*64,
        }
        assets = self.lock['previous_assets']
        for arch in replace.ARCHES:
            names = ['service-%02d' % n for n in range(47)] + ['modbus'] + ['service-%02d' % n for n in range(47, 94)]
            # Put the replaced service in the middle, so append/reorder is detected.
            for name in names:
                asset = plugin_bundle._release_image_name(name, arch)
                raw = ('retained synthetic archive %s/%s' % (arch, name)).encode()
                assets[asset] = {'sha256': sha(raw), 'size': len(raw)}
                if name != 'modbus':
                    (self.images / asset).write_bytes(raw)
            agent = f'tp-agent-linux-{arch}'
            agent_raw = ('retained agent ' + arch).encode()
            assets[agent] = {'sha256': sha(agent_raw), 'size': len(agent_raw)}
            (self.images / agent).write_bytes(agent_raw)
            for store in replace.STORES:
                entries = []
                for name in names:
                    asset = plugin_bundle._release_image_name(name, arch)
                    pin = assets[asset]
                    entry = {
                        'id': name, 'version': '1.0.2' if name == 'modbus' else '1.0.0',
                        'kind': 'service', 'source_commit': replace.PLUGIN['previous_source_commit'] if name == 'modbus' else '1' * 40,
                        'installer_commit': '2' * 40, 'image_id': image_digest(f'{arch}/{store}/{name}'.encode()),
                        'image_platform': 'linux/' + arch, 'image_archive_sha256': pin['sha256'],
                        'entrypoint': replace.ENTRYPOINT if name == 'modbus' else '/app',
                        'env': ['EXISTING=unchanged'],
                        'platform': {'binding': 'none', 'service_identifier': 'MODBUS' if name == 'modbus' else name},
                    }
                    # The old managed Modbus records lack the archive size.
                    if name != 'modbus':
                        entry['image_archive_size'] = pin['size']
                    if name == 'modbus':
                        entry['identity'] = {'token_env': 'MODBUS_THINGSPANEL_TOKEN'}
                        entry['health'] = {'port': 1503, 'path': '/health'}
                        entry['env_from_stack'] = {'MODBUS_MQTT_USERNAME': 'TP_MODBUS_MQTT_USER'}
                    entries.append(entry)
                cat = {'schema': 'thingspanel.plugin-catalog.v1',
                       'version': replace.OLD_VERSION, 'release_tag': replace.OLD_TAG,
                       'target_platform': 'linux/' + arch, 'agent_sha256': sha(agent_raw),
                       'published_at': 1000, 'expires_at': 2000, 'plugins': entries}
                if store == 'containerd':
                    cat['image_store'] = 'containerd'
                self.bases[(arch, store)] = cat
                fname = replace.catalog_name(arch, store)
                raw = replace.render(cat)
                sig = ('synthetic signature metadata, not a real signature: ' + fname).encode()
                assets[fname] = {'sha256': sha(raw), 'size': len(raw)}
                assets[fname + '.sig'] = {'sha256': sha(sig), 'size': len(sig)}
                self.lock['baselines'][f'linux/{arch}/{store}'] = {
                    'catalog_sha256': sha(raw), 'signature_sha256': sha(sig), 'agent_sha256': sha(agent_raw)}
            tag = f'thingspanel/modbus-managed:1.0.3-{arch}'
            archive = self.images / replace.candidate_name(arch)
            synthetic_archive(archive, arch, tag)
            metadata = image_metadata(archive, arch, 'modbus', entrypoint=replace.ENTRYPOINT, repo_tag=tag)
            self.lock['candidate_images'][arch] = {
                **metadata, 'source_commit': replace.PLUGIN['source_commit'],
                'release_asset': archive.name, 'repo_tag': tag,
                'artifact': {'repository': 'ThingsPanel/thingspanel-installer',
                             'workflow_path': '.github/workflows/verified-candidate.yml',
                             'run_id': 1, 'run_attempt': 1, 'head_sha': '3' * 40,
                             'name': 'synthetic-fixture-' + arch, 'id': 123,
                             'zip_sha256': '4'*64, 'metadata_sha256': '5'*64,
                             'acceptance': {'id': 456, 'name': 'synthetic-proof-' + arch,
                                            'zip_sha256': '6'*64, 'sha256': '7'*64}},
            }
        self.assertEqual(len(assets), 200)

    def prepare(self):
        replace.validate_baseline_structure(self.lock, self.bases)
        meta = replace.verify_inputs(self.lock, self.bases, self.images)
        return meta, replace.planned_catalogs(self.lock, self.bases, meta, self.revision, self.now)

    def test_replace_exactly_one_and_preserve_all_retained_values_and_assets(self):
        original = copy.deepcopy(self.bases)
        meta, catalogs = self.prepare()
        self.assertEqual(self.bases, original)
        for (arch, store), catalog in catalogs.items():
            old = original[(arch, store)]
            self.assertEqual(len(catalog['plugins']), 95)
            self.assertEqual([x['id'] for x in catalog['plugins']], [x['id'] for x in old['plugins']])
            differences = [a['id'] for a, b in zip(catalog['plugins'], old['plugins']) if a != b]
            self.assertEqual(differences, ['modbus'])
            entry = next(x for x in catalog['plugins'] if x['id'] == 'modbus')
            prior = next(x for x in old['plugins'] if x['id'] == 'modbus')
            self.assertEqual(entry['version'], '1.0.3')
            self.assertEqual(entry['source_commit'], replace.PLUGIN['source_commit'])
            self.assertEqual(entry['installer_commit'], self.revision)
            self.assertEqual(entry['image_id'], meta[arch]['image_id' if store == 'classic' else 'manifest_id'])
            self.assertEqual(entry['image_archive_size'], meta[arch]['image_archive_size'])
            self.assertEqual(entry['image_archive_sha256'], meta[arch]['image_archive_sha256'])
            for key in ('env', 'platform', 'identity', 'health', 'env_from_stack', 'entrypoint'):
                self.assertEqual(entry[key], prior[key])
            self.assertEqual(catalog['agent_sha256'], old['agent_sha256'])
            self.assertEqual(catalog['expires_at'], old['expires_at'])
            self.assertEqual(catalog['release_tag'], replace.TAG)
        replace.write_unsigned(self.out, catalogs, self.images)
        replace.verify_unsigned(self.out, self.lock, self.bases, meta, self.revision)
        self.assertEqual(len(list(self.out.iterdir())), 4)
        self.assertEqual(len(list(self.images.iterdir())), 192)

    def test_managed_only_repositories_exact_tag_and_last_layer(self):
        arch = 'amd64'
        pin = self.lock['candidate_images'][arch]
        archive = self.images / pin['release_asset']
        original = archive.read_bytes()
        with tarfile.open(archive) as source:
            manifest = json.load(source.extractfile('manifest.json'))[0]
        repo, tag = pin['repo_tag'].rsplit(':', 1)
        last = manifest['Layers'][-1].rsplit('/', 1)[1]
        good = jbytes({repo: {tag: last}})
        for data in (good, jbytes({repo: {tag: '0'*64}}),
                     jbytes({repo: {tag: last, 'extra': last}}),
                     jbytes({'unrelated': {tag: last}}),
                     ('{"%s":{"%s":"%s","%s":"%s"}}' % (repo,tag,last,tag,last)).encode()):
            archive.write_bytes(original)
            with tarfile.open(archive, 'a') as out:
                member = tarfile.TarInfo('repositories')
                member.size = len(data)
                out.addfile(member, io.BytesIO(data))
            with self.assertRaisesRegex(ValueError, 'invalid or duplicate archive member'):
                image_metadata(archive, arch, 'modbus', entrypoint=replace.ENTRYPOINT, repo_tag=pin['repo_tag'])
            if data == good:
                self.assertEqual(image_metadata(archive, arch, 'modbus', entrypoint=replace.ENTRYPOINT,
                                               repo_tag=pin['repo_tag'], managed_repositories=True)['image_id'], pin['image_id'])
            else:
                with self.assertRaisesRegex(ValueError, 'repositories'):
                    image_metadata(archive, arch, 'modbus', entrypoint=replace.ENTRYPOINT,
                                   repo_tag=pin['repo_tag'], managed_repositories=True)
        with self.assertRaisesRegex(ValueError, 'restricted'):
            image_metadata(archive, arch, 'other', repo_tag='thingspanel/other:1', managed_repositories=True)

    def test_incomplete_candidate_lock_and_old_release_identity_fail_closed(self):
        self.lock['candidate_images'].pop('arm64')
        with self.assertRaisesRegex(ValueError, 'candidate archives missing'):
            replace.verify_inputs(self.lock, self.bases, self.images)
        path = self.root / 'lock.json'
        self.lock['previous_tag'] = 'plugin-modbus-v1.0.2'
        path.write_text(json.dumps(self.lock))
        with self.assertRaisesRegex(ValueError, 'wrong reviewed release'):
            replace.load_lock(path)

    def test_baseline_old_count_duplicates_tag_store_and_variant_mismatch(self):
        original = copy.deepcopy(self.bases)
        for damage in (
            lambda c: c.update(release_tag='plugin-modbus-v1.0.2'),
            lambda c: c.update(plugins=c['plugins'][:3]),
            lambda c: c['plugins'].__setitem__(0, copy.deepcopy(c['plugins'][1])),
            lambda c: c['plugins'][0].update(env=['CHANGED=1']),
            lambda c: c.update(image_store='classic'),
        ):
            self.bases = copy.deepcopy(original)
            damage(self.bases[('amd64', 'containerd')])
            with self.assertRaises(ValueError):
                replace.validate_baseline_structure(self.lock, self.bases)

    def test_modified_retained_archive_or_agent_rejected_even_with_same_size(self):
        for filename in ('service-00-image-linux-amd64.tar', 'tp-agent-linux-arm64'):
            p = self.images / filename
            raw = p.read_bytes()
            p.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
            with self.assertRaisesRegex(ValueError, 'asset bytes differ'):
                replace.verify_inputs(self.lock, self.bases, self.images)
            p.write_bytes(raw)

    def test_missing_extra_or_symlink_input_rejected(self):
        p = self.images / 'service-00-image-linux-amd64.tar'
        raw = p.read_bytes()
        p.unlink()
        with self.assertRaisesRegex(ValueError, 'exact 190 archive'):
            replace.verify_inputs(self.lock, self.bases, self.images)
        other = self.root / 'other'
        other.write_bytes(raw)
        p.symlink_to(other)
        with self.assertRaisesRegex(ValueError, 'unsafe file'):
            replace.verify_inputs(self.lock, self.bases, self.images)
        p.unlink()
        p.write_bytes(raw)
        (self.images / 'extra').write_bytes(b'extra')
        with self.assertRaisesRegex(ValueError, 'exact 190 archive'):
            replace.verify_inputs(self.lock, self.bases, self.images)

    def test_swapped_classic_containerd_ids_and_unreviewed_archive_rejected(self):
        pin = self.lock['candidate_images']['amd64']
        pin['image_id'], pin['manifest_id'] = pin['manifest_id'], pin['image_id']
        with self.assertRaisesRegex(ValueError, 'differs from reviewed metadata'):
            replace.verify_inputs(self.lock, self.bases, self.images)
        pin['image_id'], pin['manifest_id'] = pin['manifest_id'], pin['image_id']
        path = self.images / pin['release_asset']
        raw = path.read_bytes()
        path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        with self.assertRaisesRegex(ValueError, 'asset bytes differ'):
            replace.verify_inputs(self.lock, self.bases, self.images)

    def test_wrong_entrypoint_tag_and_wrong_arch_archive_rejected(self):
        arch = 'amd64'
        pin = self.lock['candidate_images'][arch]
        path = self.images / pin['release_asset']
        for wrong_arch, tag, entrypoint in (
            ('arm64', pin['repo_tag'], replace.ENTRYPOINT),
            (arch, 'other/modbus:1.0.3', replace.ENTRYPOINT),
            (arch, pin['repo_tag'], '/app/other'),
        ):
            synthetic_archive(path, wrong_arch, tag, entrypoint)
            # Even a matching archive byte hash cannot make runtime/tag/arch
            # metadata that violates the reviewed Modbus contract acceptable.
            raw = path.read_bytes()
            pin['image_archive_sha256'] = sha(raw)
            pin['image_archive_size'] = len(raw)
            with self.assertRaises(ValueError):
                replace.verify_inputs(self.lock, self.bases, self.images)

    def test_unsigned_tamper_extra_and_nonmonotonic_publication_rejected(self):
        meta, catalogs = self.prepare()
        with self.assertRaisesRegex(ValueError, 'nonmonotonic'):
            replace.planned_catalogs(self.lock, self.bases, meta, self.revision, 1000)
        replace.write_unsigned(self.out, catalogs, self.images)
        path = self.out / replace.catalog_name('amd64', 'classic')
        raw = path.read_bytes()
        altered = json.loads(raw)
        altered['plugins'][0]['version'] = '9.0.0'
        path.write_bytes(replace.render(altered))
        with self.assertRaisesRegex(ValueError, 'unsigned catalog bytes differ'):
            replace.verify_unsigned(self.out, self.lock, self.bases, meta, self.revision)
        path.write_bytes(raw)
        (self.out / 'unapproved.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'four unsigned catalogs only'):
            replace.verify_unsigned(self.out, self.lock, self.bases, meta, self.revision)
        with self.assertRaisesRegex(ValueError, 'fresh independent directory'):
            replace.write_unsigned(self.out, catalogs, self.images)
        with self.assertRaisesRegex(ValueError, 'input images'):
            replace.write_unsigned(self.images / 'out', catalogs, self.images)

    def test_wrong_public_root_fails_before_signature_verifier(self):
        fake_root = self.root / 'fake-root.pem'
        fake_root.write_text('not a public root')
        with self.assertRaisesRegex(ValueError, 'wrong production public trust root'):
            replace.load_baselines(self.lock, fake_root, self.root)


if __name__ == '__main__':
    unittest.main()
