"""Check the exact approved delta independently of the catalog generator."""
import json
import pathlib
import runpy
import unittest

ROOT = pathlib.Path(__file__).resolve().parent / 'connector-three-candidate'
scope = runpy.run_path(str(ROOT / 'compare_release_scope.py'))


class CandidateScopeTest(unittest.TestCase):
    def setUp(self):
        self.old = {'id': 'energy-data', 'version': '1.0.4'}
        lock = json.loads((ROOT / 'expected-lock.json').read_text())
        self.new = [{'id': name, 'version': pin['version']} for name, pin in lock.items()]

    def check_rows(self, rows):
        scope['verify_rows']('catalog', {'plugins': [self.old]}, {'plugins': rows})

    def test_complete_locked_set(self):
        self.assertEqual(len(self.new), 4)
        self.check_rows([self.old, *self.new])

    def test_missing_or_wrong_version(self):
        for entry in self.new:
            others = [self.old] + [row for row in self.new if row != entry]
            with self.subTest(plugin=entry['id']), self.assertRaisesRegex(ValueError, 'add/remove'):
                self.check_rows(others)
            with self.subTest(plugin=entry['id']), self.assertRaisesRegex(ValueError, 'versions'):
                self.check_rows(others + [dict(entry, version='0.0.0')])

    def test_retained_entry_must_not_change(self):
        with self.assertRaisesRegex(ValueError, 'existing row drift'):
            self.check_rows([dict(self.old, version='1.0.3'), *self.new])
