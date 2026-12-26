"""Verify the native gateway owner uses the same installed device database and cache."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit, unquote

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('native_owner_prepare', ROOT / 'config/native/prepare.py')
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class NativeOwnerTests(unittest.TestCase):
    def test_owner_encodes_database_password_and_uses_device_cache(self):
        certificate = unittest.mock.MagicMock()
        certificate.read_bytes.return_value = b'certificate'
        with patch.object(prepare, 'CONFIG', certificate), patch.object(prepare, 'save') as save, patch.object(prepare, 'write_configuration_file'):
            prepare.configure_platform_owner({'TP_DATABASE_PASSWORD': 'p@ss/word:#'})
        name, config = save.call_args.args
        self.assertEqual(name, 'platform-owner.json')
        parsed = urlsplit(config['databaseURL'])
        self.assertEqual(unquote(parsed.password), 'p@ss/word:#')
        self.assertEqual((parsed.hostname, parsed.path), ('postgres', '/ThingsPanel'))
        self.assertEqual(config['gatewayRedisURL'], 'redis://:redis@redis:6379/1')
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
        for name in ('platform-owner.json', 'platform-messages.yaml', 'reader-ca.pem'):
            path = 'config/native/' + name
            self.assertIn(path, updater.WATCHED)
            self.assertIn(path, updater.ACTIVATION_FILES)
