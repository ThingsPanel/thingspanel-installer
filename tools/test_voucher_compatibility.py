"""Verify the compatible-release installer does not migrate an unrelated database."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    'update_voucher_test', Path(__file__).resolve().parents[1] / 'config/native/update.py')
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)


class VoucherCompatibilityTests(unittest.TestCase):
    def invoke(self, image='mirror/thingspanel-go:v1.4.8', **changes):
        env = {'GOTP_DB_PSQL_HOST': 'postgres', 'GOTP_DB_PSQL_PORT': '5432', 'GOTP_DB_PSQL_DBNAME': 'ThingsPanel',
               'GOTP_RELATIONAL_POSTGRES_PLATFORM_HOST': 'postgres',
               'GOTP_RELATIONAL_POSTGRES_PLATFORM_PORT': '5432',
               'GOTP_RELATIONAL_POSTGRES_PLATFORM_DATABASE': 'ThingsPanel', **changes}
        config = {'services': {'backend': {'image': image, 'environment': env}, 'postgres': {}}}
        with patch.object(update, 'run_command', side_effect=[json.dumps(config).encode(), b'']) as call:
            update.upgrade_service_voucher_148(Path('/fixture'))
        return call.call_args_list

    def test_selected_platform(self):
        for version in ('v1.4.8', 'v1.4.9'):
            with self.subTest(version=version):
                calls = self.invoke(image='mirror/thingspanel-go:' + version)
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[-1].kwargs['data'], update.VOUCHER_148_SQL)
                self.assertIn('ON_ERROR_STOP=1', calls[-1].args[0])
                self.assertIn('ThingsPanel', calls[-1].args[0])

    def test_different_release_or_external_database(self):
        for kw in [{'image': 'mirror/thingspanel-go:v1.4.10'}, {'image': 'mirror/thingspanel-go:v1.4.9-rc.1'},
                   {'image': 'mirror/thingspanel-go@sha256:abc'}, {'image': 'mirror/custom-go:v1.4.9'}, {'GOTP_DB_PSQL_HOST': 'external'},
                   {'GOTP_RELATIONAL_POSTGRES_PLATFORM_DATABASE': 'other'}, {'GOTP_DB_PSQL_PORT': '5433'}]:
            with self.subTest(kw=kw):
                self.assertEqual(len(self.invoke(**kw)), 1)

    def test_149_keeps_external_database_and_port_guards(self):
        for changes in ({'GOTP_DB_PSQL_HOST': 'external'},
                        {'GOTP_RELATIONAL_POSTGRES_PLATFORM_HOST': 'external'},
                        {'GOTP_RELATIONAL_POSTGRES_PLATFORM_DATABASE': 'other'},
                        {'GOTP_DB_PSQL_DBNAME': 'other'},
                        {'GOTP_DB_PSQL_PORT': '5433'},
                        {'GOTP_RELATIONAL_POSTGRES_PLATFORM_PORT': '5433'}):
            with self.subTest(changes=changes):
                self.assertEqual(len(self.invoke(image='mirror/thingspanel-go:v1.4.9', **changes)), 1)
