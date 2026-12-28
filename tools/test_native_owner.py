"""Verify the native gateway owner uses the same installed device database and cache."""
import hashlib
import importlib.util
import json
import tempfile
import re
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit, unquote

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('native_owner_prepare', ROOT / 'config/native/prepare.py')
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class NativeOwnerTests(unittest.TestCase):
    def test_prepare_native_auth_and_refresh_runtime_checksums(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root / 'config/native'
            (config / 'broker').mkdir(parents=True)
            for filename in ('internal.crt', 'broker/owner.crt'):
                (config / filename).write_bytes(b'test certificate')
            for component in ('encore', 'notification'):
                name = 'runtime.' + component + '.json'
                (config / name).write_bytes((ROOT / 'config/native' / name).read_bytes())
            def mock_openssl(*args):
                if args[:2] == ('openssl', 'req'):
                    for option in ('-keyout', '-out'):
                        Path(args[args.index(option) + 1]).write_bytes(b'fixture')
                return 'certificate'

            with (patch.object(prepare.os, 'geteuid', return_value=1000, create=True),
                  patch.object(prepare, 'ROOT', root), patch.object(prepare, 'CONFIG', config),
                  patch.object(prepare, 'command', side_effect=mock_openssl),
                  patch.object(prepare, 'configure_broker_tls'),
                  patch.object(prepare, 'thingsvis_auth_settings', return_value={})):
                first = prepare.configure()
                (config / 'runtime.encore.json').write_bytes(b'{}')
                after = prepare.configure()
            auth = json.loads((config / 'auth-owner.json').read_bytes())
            self.assertTrue(first['TP_JWT_KEY'] == after['TP_JWT_KEY'] == auth['signingKey'])
            self.assertEqual(len({after['TP_NOTIFICATION_' + name + '_TOKEN']
                                  for name in ('READER', 'VERIFICATION', 'SERVICE')}), 3)
            self.assertNotEqual(first['TP_AUTH_ENCORE_SHA256'], after['TP_AUTH_ENCORE_SHA256'])
            for component in ('encore', 'notification'):
                digest = hashlib.sha256((config / ('runtime.' + component + '.json')).read_bytes()).hexdigest()
                self.assertEqual(after['TP_AUTH_' + component.upper() + '_SHA256'], digest)

    def test_authentication_gateway(self):
        nginx = (ROOT / 'niginx.conf').read_text(encoding='utf-8')
        route = next(line.split()[2] for line in nginx.splitlines() if 'location ~ ^/api/v1/(auth/' in line)
        for path in ('login', 'auth/login-options', 'user/detail', 'user/refresh', 'user/logout',
                     'board/user/update/password', 'user/update', 'verification/code', 'reset/password',
                     'tenant/super-admin/init', 'tenant/email/register'):
            self.assertRegex('/api/v1/' + path, route)
        for path in ('user/list', 'user/update/other', 'tenant/market-register', 'login/other'):
            self.assertNotRegex('/api/v1/' + path, route)
        self.assertIn('location ^~ /automation-core/api/ { return 404; }', nginx)

    def test_owner_encodes_database_password_and_uses_device_cache(self):
        certificate = unittest.mock.MagicMock()
        certificate.read_bytes.return_value = b'certificate'
        with patch.object(prepare, 'CONFIG', certificate), patch.object(prepare, 'save') as save, patch.object(prepare, 'write_configuration_file'):
            prepare.configure_platform_owner({'TP_DATABASE_PASSWORD': 'p@ss/word:#', 'TP_JWT_KEY': 'k' * 64})
        auth_name, auth = save.call_args_list[0].args
        self.assertEqual(auth_name, 'auth-owner.json')
        self.assertTrue(auth['sameOriginOnly'])
        self.assertEqual(auth['signingKey'], 'k' * 64)
        self.assertEqual(auth['databaseUrl'], save.call_args.args[1]['databaseURL'])
        name, config = save.call_args.args
        self.assertEqual(name, 'platform-owner.json')
        parsed = urlsplit(config['databaseURL'])
        self.assertEqual(unquote(parsed.password), 'p@ss/word:#')
        self.assertEqual((parsed.hostname, parsed.path), ('postgres', '/ThingsPanel'))
        self.assertEqual(auth['redisUrl'], 'redis://:redis@redis:6379/1')
        self.assertEqual(config['messagesFile'], '/run/config/platform-messages.yaml')

    def test_readings_role_has_only_column_reads(self):
        with patch.object(prepare, 'sql') as sql:
            prepare.provision_native_readings({'TP_NATIVE_READINGS_PASSWORD': 'a' * 64})
        database, statement = sql.call_args.args
        self.assertEqual(database, 'ThingsPanel')
        self.assertIn('GRANT SELECT (device_id,tenant_id,key,ts,number_v,bool_v,string_v)', statement)
        self.assertNotIn('GRANT ALL', statement)
        self.assertNotIn('SUPERUSER', statement)
        for bad in ("x'; SELECT 1; --", '', 'short'):
            with self.assertRaises(RuntimeError), patch.object(prepare, 'sql') as sql:
                prepare.provision_native_readings({'TP_NATIVE_READINGS_PASSWORD': bad})
            sql.assert_not_called()

    def test_generated_owner_files_participate_in_recovery(self):
        updater = prepare.update_files()
        for name in ('auth-owner.json', 'auth-rsa.pem', 'platform-owner.json', 'platform-messages.yaml', 'reader-ca.pem'):
            path = 'config/native/' + name
            self.assertIn(path, updater.WATCHED)
            self.assertIn(path, updater.ACTIVATION_FILES)
