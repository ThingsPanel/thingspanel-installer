import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import review_connector_pair as review
import stage_connector_pair as stage


class TestPair(unittest.TestCase):
    def setUp(self):
        self.lock = review.reviewed()
        self.previous = dict(id=504965385, draft=False, prerelease=False, tag_name='plugin-connectors-v1.0.21',
                             assets=[dict(a, state='uploaded') for a in self.lock['originals'].values()])
        assets = []
        for arch in ('amd64', 'arm64'):
            for p in self.lock['catalogs'][f'catalog-linux-{arch}.json']['additions']:
                name = p['id'] + '-image-linux-' + arch + '.tar'
                assets.append(dict(name=name, state='uploaded', id=stage.PINNED[name],
                                   size=p['image_archive_size'], digest='sha256:' + p['image_archive_sha256']))
        self.draft = dict(id=507548392, draft=True, prerelease=True, tag_name=review.TAG,
                          target_commitish=self.lock['source'], assets=assets)

    def check(self):
        return stage.validate_releases(self.lock, self.previous, self.draft)

    def test_round_trip(self):
        self.assertEqual(len(self.check()), 4)
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            review.prepare(out)
            for name in self.lock['catalogs']:
                approved = json.loads((review.ROOT / 'plugins/connectors' / name).read_text())
                pair = json.loads((out / name).read_text())
                self.assertEqual(pair['plugins'][:100], approved['plugins'])
                self.assertEqual(len(pair['plugins']), 102)
                self.assertEqual(pair['agent_sha256'], approved['agent_sha256'])

    def test_reject_release_change(self):
        for key, value in [('draft', False), ('prerelease', False), ('id', 1),
                           ('tag_name', 'other'), ('target_commitish', 'main')]:
            with patch.dict(self.draft, {key: value}), self.assertRaises(ValueError):
                self.check()

    def test_retained_input_change(self):
        self.previous['assets'][0]['digest'] = 'sha256:' + '1'*64
        with self.assertRaises(ValueError):
            self.check()

    def test_candidate_drift(self):
        for key in ('id', 'digest', 'size', 'state'):
            with patch.dict(self.draft['assets'][0], {key: None}), self.assertRaises(ValueError):
                self.check()

    def test_extra_asset(self):
        self.draft['assets'].append(dict(name='unexpected', state='uploaded'))
        with self.assertRaises(ValueError):
            self.check()

    def test_wrong_store(self):
        self.lock['catalogs']['catalog-linux-amd64-containerd.json']['additions'][0]['version'] = '2'
        with tempfile.TemporaryDirectory() as directory, patch.object(review, 'reviewed', return_value=self.lock):
            with self.assertRaises(ValueError):
                review.prepare(Path(directory))


if __name__ == '__main__':
    unittest.main()
