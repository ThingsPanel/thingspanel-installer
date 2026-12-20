"""Keep the standalone installer coordinated with the public release."""
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class NotificationDefaults(unittest.TestCase):
    def setUp(self):
        self.compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')

    def test_platform_images_follow_version(self):
        version = (ROOT / 'VERSION').read_text().strip()
        images = re.findall(r'/thingspanel/(thingspanel-[a-z]+):([^}\s]+)', self.compose)
        self.assertEqual({name for name, _ in images}, {
            'thingspanel-go', 'thingspanel-vue', 'thingspanel-encore', 'thingspanel-mosquitto'})
        self.assertEqual({tag for _, tag in images}, {version})

    def test_default_stack_requires_no_image_overlay(self):
        for service in ('smtp', 'unipush', 'webhook', 'dingtalk', 'aliyunsms', 'core'):
            self.assertIn(f'\n  notification-{service}:\n', self.compose)
        for plugin in ('SMTP', 'UNIPUSH', 'WEBHOOK'):
            self.assertIn(f'NOTIFICATION_DEFAULT_{plugin}_BOOTSTRAP: "true"', self.compose)
        self.assertNotIn('NOTIFICATION_DEFAULT_DINGTALK_BOOTSTRAP', self.compose)
        self.assertNotIn('NOTIFICATION_DEFAULT_ALIYUNSMS_BOOTSTRAP', self.compose)
        self.assertIn('TP_INSTALL_PLUGIN: aliyunsms', self.compose)
        self.assertIn('NOTIFICATION_INSTALL_SOCKET: /ipc/install.sock', self.compose)
        self.assertIn('NOTIFICATION_SOURCE_BRIDGE_ENABLED=true', self.compose)
        self.assertIn('TP_NOTIFICATION_URL: https://frontend:8443', self.compose)
