"""Verify the native gateway owner uses the same installed device database and cache."""
import importlib.util
from pathlib import Path
import unittest
import tempfile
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

    def test_control_prerequisite_precedes_admission_and_fails_closed(self):
        with tempfile.TemporaryDirectory() as path:
            community = Path(path)
            admission = community / 'expected_admissions.sql'
            admission.write_text('EXACT ADMISSION', encoding='utf-8')
            with patch.object(prepare, 'apply_migrations') as migrate, patch.object(prepare, 'sql') as sql:
                with self.assertRaisesRegex(RuntimeError, 'sql/31.sql'):
                    prepare.prepare_control_schema(community, admission)
                migrate.assert_not_called()
                sql.assert_not_called()
                identity = community / '31.sql'
                identity.write_text('EXACT IDENTITY', encoding='utf-8')
                order = []
                migrate.side_effect = lambda *_: order.append('identity')
                sql.side_effect = lambda *_: order.append('admission')
                prepare.prepare_control_schema(community, admission)
                self.assertEqual(order, ['identity', 'admission'])
                migrate.assert_called_once_with('ThingsPanel', prepare.EXTRA_COMMUNITY_COMPONENT, [identity])
                sql.assert_called_once_with('ThingsPanel', 'EXACT ADMISSION')
                sql.reset_mock()
                migrate.side_effect = RuntimeError('migration failure')
                with self.assertRaisesRegex(RuntimeError, 'migration failure'):
                    prepare.prepare_control_schema(community, admission)
                sql.assert_not_called()

    def test_business_roles(self):
        env = {'TP_' + key + '_PASSWORD': 'a' * 64 for key, *_ in prepare.BUSINESS_ROLES}
        with patch.object(prepare, 'sql') as execute:
            prepare.provision_business(env)
        control, command, alert = [call.args for call in execute.call_args_list]
        self.assertEqual([control[0], command[0], alert[0]], ['ThingsPanel', 'ThingsPanel', 'notification'])
        self.assertIn('INSERT ON public.command_set_logs', control[1])
        self.assertIn('canonical_sha256', command[1])
        self.assertIn('security_barrier=true', alert[1])
        self.assertIn('ON public.tp_alarm_notification_receipts TO tp_alarm_receipts', alert[1])
        for _, text in (control, command, alert):
            self.assertNotIn('GRANT ALL', text)
            self.assertNotIn('SUPERUSER', text)
        for _, text in (command, alert):
            self.assertNotIn('INSERT', text)
            self.assertNotIn('UPDATE', text)
        with patch.object(prepare, 'sql') as execute, self.assertRaises(RuntimeError):
            prepare.provision_business(dict(env, TP_NATIVE_CONTROL_PASSWORD="bad'"))
        execute.assert_not_called()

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
