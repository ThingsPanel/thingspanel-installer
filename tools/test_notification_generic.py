import json
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class GenericRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads(subprocess.check_output(['docker', 'compose', '-f', str(ROOT/'docker-compose.yml'), 'config', '--no-interpolate', '--format', 'json']))

    def test_only_manager_has_docker_socket(self):
        owners = []
        for name, service in self.config['services'].items():
            for mount in service.get('volumes', []):
                if mount.get('target') == '/var/run/docker.sock':
                    owners.append(name)
        self.assertEqual(owners, ['notification-manager'])

    def test_gateway_secrets_and_state_are_readonly(self):
        gateway = self.config['services']['notification-gateway']
        self.assertEqual(gateway['image'], 'alpine:3.21')
        self.assertNotIn('ports', gateway)
        self.assertTrue(gateway['read_only'])
        for mount in gateway['volumes']:
            self.assertTrue(mount.get('read_only'))
        self.assertNotIn('NOTIFICATION_KEYRING_B64', gateway.get('environment', {}))

    def test_old_image_waits_and_certificate_is_prepared(self):
        manager = self.config['services']['notification-manager']
        self.assertIn('exec sleep infinity', manager['command'][0])
        self.assertIn('notification-gateway', (ROOT/'config/native/prepare.py').read_text())
        core = self.config['services']['notification-core']['environment']
        self.assertEqual(core['NOTIFICATION_GENERIC_INSTALL_SOCKET'], '/ipc/generic.sock')
        self.assertIn('https://notification-gateway:5443', core['NOTIFICATION_PLUGIN_ALLOWED_ORIGINS'])

if __name__ == '__main__':
    unittest.main()
