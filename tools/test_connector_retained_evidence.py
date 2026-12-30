"""Offline real public signatures/archives when independently retained fixtures supplied."""
import dataclasses
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import time
import unittest
from unittest.mock import patch

import connector_release_selection as selector
import connector_retained_evidence as cache
from test_connector_release_selection import up, ROOT

SHA = lambda raw: hashlib.sha256(raw).hexdigest()


class RetentionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.review = self.root / 'review'
        self.review.mkdir()
        self.saved = self.root / 'saved'
        self.saved.mkdir(mode=0o700)
        self.keyfile = self.root / 'root.pem'
        self.keyfile.write_bytes(up.PLUGIN_TRUST_PEM)
        self.cache = cache.RetainedEvidenceCache(self.saved, self.keyfile)

    def sample(self, release=17, arch='amd64', store='classic'):
        if release == 17:
            base = ROOT / 'plugins/connectors'
            archive = os.environ.get('SUNSPEC_LOCAL_OLD_ARCHIVE')
            plugin = 'sunspec'
            version = '1.0.0'
        elif release == 18:
            base = os.environ.get('SUNSPEC_V118_SIGNED')
            archive = os.environ.get('SUNSPEC_V118_ARCHIVE_' + arch.upper())
            plugin = 'sunspec'
            version = '2.0.0'
        else:
            base = os.environ.get('OCPP_V119_SIGNED')
            archive = os.environ.get('OCPP_V119_ARCHIVE_' + arch.upper())
            plugin = 'ocpp'
            version = '2.0.0'
        if not base or not archive:
            self.skipTest('exact public retained catalog/archive fixture unavailable')
        name = f'catalog-linux-{arch}' + ('-containerd' if store == 'containerd' else '') + '.json'
        cat = Path(base) / name
        data = json.loads(cat.read_bytes())
        # Independent approved fixture pin comes from separately verified receipt,
        # not from trusting arbitrary newly supplied bytes.
        for item in data['plugins']:
            if item['id'] == plugin:
                entry = item
                break
        expected = {
            (17,'amd64','classic'): '5adade0b617b27be1d1a10c71c1c07cb7a2a6d842817d20c5b9ba4617e4c4f29',
            (17,'amd64','containerd'): '244d83c9a9099be382ce95acef1c9a6af29f1b74178102d6bbb46568985225b1',
            (18,'amd64','classic'): '3ac8fc3fe81ffb4e3160fedac658fa8df902dba51ddc9c261e0de3e8eb950127',
            (18,'amd64','containerd'): 'cf4648fdcb3d51dc452f0b4fbea9cc352f6463152b9beb69ddafe03305ec14fb',
            (18,'arm64','classic'): '6b24d74944b947a16987c631756bfa473de9001f08b7215c8a34c9c63ed97ef7',
            (18,'arm64','containerd'): '64cfde5a3045595b692368dca313c143bcb9fcad871c62d9969cd4cb0fc73483',
            (19,'amd64','classic'): '0a78284297b6032db1521479560aac408e175f1dafdfa66892cf91d88904d278',
            (19,'amd64','containerd'): '2e5ea279cffe4e92459332dec46e681e28bb5db6c40cf3268ae2d6e8d64531ef',
            (19,'arm64','classic'): '0a4105413b24bbcec742499a537a44c529b6af8275978256897352d6a71841e0',
            (19,'arm64','containerd'): '20857ad329aaa5dbc621e30eb2f500baae064e8957a4b8ad34980abe3979443a',
        }[(release,arch,store)]
        self.assertEqual(SHA(cat.read_bytes()), expected)
        key = cache.ReleaseKey(f'plugin-connectors-v1.0.{release}', plugin, version,
                               'linux/'+arch, store, expected)
        assets = {name: cat, name+'.sig': Path(str(cat)+'.sig'),
                  f'{plugin}-image-linux-{arch}.tar': Path(archive)}
        def fetch(url, path, limit):
            src = assets[url.rsplit('/', 1)[1]]
            self.assertLessEqual(src.stat().st_size, limit)
            path.write_bytes(src.read_bytes())
        now = data['published_at'] + 1
        with patch.object(time, 'time', return_value=now):
            review = selector.select_connector_release(key.target_platform, release_tag=key.release_tag,
                plugin_id=plugin, version=version, expected_catalog_sha256=expected,
                trust_root=self.keyfile, stage_parent=self.review, containerd=store=='containerd',
                downloader=fetch)
            result = self.cache.retain(key, review)
        self.assertEqual(result.image_id, entry['image_id'])
        return key, review, result, now

    def test_real_v117_restart_and_idempotence(self):
        key, review, result, now = self.sample()
        with patch.object(time, 'time', return_value=now):
            fresh = cache.RetainedEvidenceCache(self.saved, self.keyfile)
            self.assertEqual(fresh.review(key), result)
            self.assertEqual(fresh.retain(key, review), result)
        self.assertFalse(hasattr(result, 'archive_path'))
        variant, record = self.cache._paths(key)
        self.assertEqual(stat.S_IMODE(record.stat().st_mode), 0o700)
        self.assertTrue(all(stat.S_IMODE(f.stat().st_mode) == 0o600 for f in record.iterdir()))
        self.assertEqual(variant.read_text(), key.catalog_sha256)

    def test_real_v117_containerd_distinct(self):
        classic = self.sample()[2]
        containerd = self.sample(store='containerd')[2]
        self.assertNotEqual(classic.key.catalog_sha256, containerd.key.catalog_sha256)
        self.assertNotEqual(classic.image_id, containerd.image_id)
        self.assertEqual(classic.image_archive_sha256, containerd.image_archive_sha256)

    def test_real_v118_and_v119_siblings_all_variants(self):
        for release in (18,19):
            for arch in ('amd64','arm64'):
                for store in ('classic','containerd'):
                    with self.subTest(release=release,arch=arch,store=store):
                        key, _, result, now = self.sample(release,arch,store)
                        with patch.object(time, 'time', return_value=now):
                            self.assertEqual(self.cache.review(key),result)

    def test_expired_fresh_denied_readback_matching_existing_generation_only(self):
        key, review, result, now = self.sample()
        receipt = cache.AcceptedGeneration('accepted-fixture-generation-7',result,now)
        with patch.object(time, 'time', return_value=result.expires_at):
            with self.assertRaises(cache.EvidenceExpired):
                self.cache.review(key)
            with self.assertRaises(cache.EvidenceExpired):
                self.cache.retain(key, review)
            lookup = lambda ref: receipt if ref == receipt.reference else None
            self.assertEqual(self.cache.readback_accepted(key,receipt.reference,
                             trusted_generation_lookup=lookup),result)
            with self.assertRaises(cache.EvidenceInvalid):
                self.cache.readback_accepted(key,'unknown',trusted_generation_lookup=lookup)
            for bad in (dataclasses.replace(receipt, accepted_at=result.expires_at),
                        dataclasses.replace(receipt,evidence=dataclasses.replace(result,entry_sha256='0'*64))):
                with self.assertRaises(cache.EvidenceInvalid):
                    self.cache.readback_accepted(key,receipt.reference, trusted_generation_lookup=lambda _:bad)

    def test_missing_and_collision_and_foreign_identity(self):
        key, review, result, now = self.sample()
        with patch.object(time,'time',return_value=now):
            for foreign in (dataclasses.replace(key,version='9.0.0'),dataclasses.replace(key,target_platform='linux/arm64')):
                with self.assertRaises(cache.EvidenceMissing):
                    self.cache.review(foreign)
                with self.assertRaises(cache.EvidenceInvalid):
                    self.cache.retain(foreign,review)
            bad = dataclasses.replace(key,catalog_sha256='0'*64)
            with self.assertRaisesRegex(cache.EvidenceInvalid,'collision'):
                self.cache.review(bad)
            self.assertEqual(self.cache.review(key),result)

    def test_tampering_denied_no_repair_or_overwrite(self):
        key,review,result,now=self.sample()
        _,record=self.cache._paths(key)
        with patch.object(time,'time',return_value=now):
            for name in ('catalog.json','catalog.json.sig','record.json','image.tar'):
                path=record/name
                raw=path.read_bytes()
                path.write_bytes(bytes([raw[0]^1])+raw[1:])
                with self.assertRaises(cache.EvidenceInvalid):
                    self.cache.review(key)
                with self.assertRaises(cache.EvidenceInvalid):
                    self.cache.retain(key,review)
                self.assertNotEqual(path.read_bytes(),raw)
                path.write_bytes(raw)
            self.assertEqual(self.cache.review(key),result)

    def test_missing_pin_or_archive_not_repaired(self):
        key,review,_,now=self.sample()
        variant,record=self.cache._paths(key)
        with patch.object(time,'time',return_value=now):
            raw=variant.read_bytes()
            variant.unlink()
            with self.assertRaises(cache.EvidenceMissing):
                self.cache.review(key)
            with self.assertRaises(cache.EvidenceMissing):
                self.cache.retain(key,review)
            self.assertFalse(variant.exists())
            variant.write_bytes(raw)
            variant.chmod(0o600)
            (record/'image.tar').unlink()
            with self.assertRaises(cache.EvidenceMissing):
                self.cache.review(key)
            with self.assertRaises(cache.EvidenceMissing):
                self.cache.retain(key,review)
            self.assertFalse((record/'image.tar').exists())

    def test_symlink_and_permissions_denied(self):
        key,review,_,now=self.sample()
        _,record=self.cache._paths(key)
        image=record/'image.tar'
        with patch.object(time,'time',return_value=now):
            image.chmod(0o644)
            with self.assertRaises(cache.EvidenceInvalid):
                self.cache.review(key)
            image.chmod(0o600)
            image.unlink()
            image.symlink_to(review.archive_path)
            with self.assertRaises(cache.EvidenceInvalid):
                self.cache.review(key)

    def test_bad_key_and_unofficial_root_denied(self):
        key,_,_,now=self.sample()
        with patch.object(time,'time',return_value=now):
            self.keyfile.write_bytes(b'invalid key')
            with self.assertRaises(cache.EvidenceInvalid):
                self.cache.review(key)
            with self.assertRaises(cache.EvidenceInvalid):
                self.cache.review(dataclasses.replace(key,release_tag='../outside'))

if __name__=='__main__':
    unittest.main()
