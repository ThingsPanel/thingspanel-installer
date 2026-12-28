"""Synthetic draft state/receipt tests only, no remote actions or secret."""
import unittest
from unittest.mock import patch
from pathlib import Path

import stage_modbus_v103_draft as draft
import replace_modbus_v103_catalog as cat


class DraftFixture(unittest.TestCase):
    def setUp(self):
        self.id = '1234'
        self.rev = '1' * 40
        self.url = f'https://uploads.github.com/repos/{draft.REPO}/releases/{self.id}/assets'
        self.state = {'id': int(self.id), 'tag_name': cat.TAG, 'target_commitish': self.rev,
                      'draft': True, 'upload_url': self.url + '{?name,label}'}
        self.names = [cat.candidate_name(a) for a in cat.ARCHES] + ['retained.tar']
        self.pins = {name: {'sha256': '2' * 64, 'size': 4, 'path': Path(name)} for name in self.names}
        self.remote = {name: self.receipt(name) for name in self.names[:2]}

    def receipt(self, name):
        return {'name': name, 'digest': 'sha256:' + self.pins[name]['sha256'],
                'size': self.pins[name]['size'], 'id': 123, 'state': 'uploaded'}

    def test_reject_wrong_target_or_changed_draft_state(self):
        for field, value in [('id', 1), ('target_commitish', '2'*40),
                             ('draft', False), ('tag_name', cat.OLD_TAG),
                             ('upload_url', 'https://elsewhere.invalid')]:
            with self.assertRaises(ValueError):
                draft.validate_release({**self.state, field: value}, self.id, cat.TAG, self.rev, True)
        self.assertEqual(draft.validate_release(self.state, self.id, cat.TAG, self.rev, True), self.url)

    def test_remote_pin_and_inventory_checks(self):
        for damage in ({'digest': 'sha256:' + '3'*64}, {'size': 3}, {'state': 'starter'}, {'id': False}):
            current = {**self.remote, self.names[0]: {**self.remote[self.names[0]], **damage}}
            with self.assertRaises(ValueError):
                draft.matches(current, self.pins, False)
        with self.assertRaises(ValueError):
            draft.matches({**self.remote, 'other': {}}, self.pins, False)
        with self.assertRaises(ValueError):
            draft.matches(self.remote, self.pins, True)

    def test_upload_only_missing_not_overwrite_and_requires_two_candidate_assets(self):
        def upload(*args):
            self.assertEqual(args[:3], ('-X', 'POST', self.url + '?name=retained.tar'))
            receipt = self.receipt('retained.tar')
            self.remote['retained.tar'] = receipt
            return receipt
        with patch.object(draft, 'release', return_value=self.url) as state, \
             patch.object(draft, 'asset_inventory', side_effect=lambda *_: self.remote.copy()), \
             patch.object(draft, 'gh_json', side_effect=upload) as api:
            draft.upload(self.id, self.rev, self.pins)
            api.assert_called_once()
            self.assertEqual(state.call_count, 3)
            self.remote.pop(self.names[0])
            with self.assertRaisesRegex(ValueError, 'originally reviewed draft archives missing'):
                draft.upload(self.id, self.rev, self.pins)
            api.assert_called_once()

    def test_never_upload_to_public_draft(self):
        with patch.object(draft, 'release', side_effect=ValueError('not draft')), \
             patch.object(draft, 'gh_json') as api:
            with self.assertRaises(ValueError):
                draft.upload(self.id, self.rev, self.pins)
            api.assert_not_called()


if __name__ == '__main__':
    unittest.main()
