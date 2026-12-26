"""Release-side tests use synthetic archive data only, never production signing keys."""
import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

from build_connector_catalog import image_metadata


class ConnectorArchiveTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / 'fins-image-linux-amd64.tar'

    def archive(self, *, uid='65534:65534', mutate=False, mismatch=False, tag='thingspanel/fins-connector:1.0.0-amd64'):
        with tarfile.open(self.path, 'w') as output:
            def add(key, raw):
                member = tarfile.TarInfo(key)
                member.size = len(raw)
                output.addfile(member, io.BytesIO(raw))

            def blob(raw, corrupt=False):
                digest = hashlib.sha256(raw).hexdigest()
                path = 'blobs/sha256/' + digest
                add(path, b'x' * len(raw) if corrupt else raw)
                return {'size': len(raw), 'digest': 'sha256:' + digest}, path

            config = {'architecture': 'amd64', 'os': 'linux', 'config': {'User': uid, 'Entrypoint': ['/app']}}
            conf, config_path = blob(json.dumps(config).encode())
            layer, layer_path = blob(b'fixture', mutate)
            item, _ = blob(json.dumps({'config': conf, 'layers': [layer]}).encode())
            item['mediaType'] = 'application/vnd.oci.image.manifest.v1+json'
            add('index.json', json.dumps({'manifests': [item]}).encode())
            add('manifest.json', json.dumps([{'Config': config_path, 'RepoTags': [tag],
                                              'Layers': [] if mismatch else [layer_path]}]).encode())
            return conf['digest'], item['digest']

    def test_both_digest_types(self):
        config, manifest = self.archive()
        verified = image_metadata(self.path, 'amd64', 'fins')
        self.assertEqual(verified['image_id'], config)
        self.assertEqual(verified['manifest_id'], manifest)
        self.assertEqual(verified['image_archive_sha256'], hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_rejects_invalid_candidate(self):
        for kwargs in [{'uid': '0'}, {'mutate': True}, {'mismatch': True}, {'tag': 'tp-live48/fins:lab'}]:
            with self.subTest(**kwargs):
                self.archive(**kwargs)
                with self.assertRaises(ValueError):
                    image_metadata(self.path, 'amd64', 'fins')
        self.archive()
        with self.assertRaises(ValueError):
            image_metadata(self.path, 'arm64', 'fins')
