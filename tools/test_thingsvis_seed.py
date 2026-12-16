import importlib.util
import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch


repo = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('installer_prepare', repo / 'config/native/prepare.py')
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)
SEED = 'TP_THINGSVIS_SEED_ADMIN_PASSWORD'
AUTH = 'TP_THINGSVIS_AUTH_SECRET'


class ThingsVisSeedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.env = root / '.env'
        config = root / 'config/native'
        config.mkdir(parents=True)
        for name in ('internal.crt', 'notification-smtp.pem', 'notification-unipush.pem'):
            (config / name).write_text('fixture')
        for mock in (patch.object(prepare, 'ROOT', root), patch.object(prepare, 'CONFIG', config),
                     patch.object(prepare, 'configure_broker_tls'),
                     patch.object(prepare, 'command', return_value='fixture'),
                     patch.dict(os.environ, {}, clear=True)):
            mock.start()
            self.addCleanup(mock.stop)

    def test_generated_once_and_forwarded_only_to_server(self):
        first = prepare.configure()
        self.assertGreaterEqual(len(first[SEED]), 32)
        self.assertGreaterEqual(len(set(first[SEED])), 6)
        self.assertTrue(first[SEED] != first[AUTH])
        saved = self.env.read_bytes()
        second = prepare.configure()
        self.assertTrue(first[SEED] == second[SEED])
        self.assertTrue(saved == self.env.read_bytes())
        compose = (repo / 'docker-compose.yml').read_text(encoding='utf-8')
        server = compose.split('\n  thingsvis-server:\n', 1)[1].split('\n  thingsvis-studio:\n', 1)[0]
        self.assertEqual(compose.count(SEED), 1)
        self.assertIn('SEED_ADMIN_PASSWORD=${' + SEED + ':?', server)
        self.assertIn('THINGSPANEL_API_URL=http://backend:9999', server)
        self.assertIn('thingsvis-server:v1.0.25.1', server)
        self.assertNotIn('TP_THINGSVIS_IMAGE', first)

    def test_verified_upgrade_adds_seed_without_replacing_signing_key_or_user_settings(self):
        key = secrets.token_hex(32)
        self.env.write_text(f'# keep\nHTTP_PORT=8181\n{AUTH}={key}\n'
                            'TP_THINGSVIS_AUTH_POLICY=verified-sso-v1\n'
                            'TP_THINGSVIS_AUTH_POLICY_TARGET=verified-sso-v1\n')
        supplied = secrets.token_hex(32)
        with patch.dict(os.environ, {SEED: supplied}):
            first = prepare.configure()
        self.assertTrue(first[AUTH] == key and first[SEED] == supplied)
        self.assertTrue(prepare.configure()[SEED] == supplied)
        self.assertTrue(self.env.read_text().startswith('# keep\nHTTP_PORT=8181\n'))

    def test_legacy_signing_secret_rotates_only_once(self):
        old = secrets.token_hex(32)
        self.env.write_text(f'{AUTH}={old}\n')
        first = prepare.configure()
        self.assertTrue(first[AUTH] != old)
        self.assertTrue(first[AUTH] == prepare.configure()[AUTH])
        self.assertEqual(first['TP_THINGSVIS_AUTH_POLICY'], 'verified-sso-v1')

    def test_invalid_ambiguous_or_reused_seed_leaves_env_untouched(self):
        key = secrets.token_hex(32)
        for seed in ('short', 'x' * 32, key, f'{key}\n{SEED}={key}'):
            self.env.write_text(f'{AUTH}={key}\n{SEED}={seed}\n')
            initial = self.env.read_bytes()
            with self.assertRaises(RuntimeError) as error:
                prepare.configure()
            self.assertTrue(seed not in str(error.exception))
            self.assertTrue(self.env.read_bytes() == initial)

    def test_refuse_old_image_that_prints_password(self):
        self.env.write_text('TP_THINGSVIS_IMAGE=example.com/thingsvis-server:v1.0.23\n')
        with self.assertRaisesRegex(RuntimeError, 'v1.0.24'):
            prepare.configure()
        self.assertNotIn(SEED, self.env.read_text())
