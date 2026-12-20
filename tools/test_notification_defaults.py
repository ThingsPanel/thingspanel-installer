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
        for service in ('smtp', 'unipush', 'webhook', 'dingtalk', 'aliyunsms', 'aliyunvoice', 'wecom', 'core'):
            self.assertIn(f'\n  notification-{service}:\n', self.compose)
        for plugin in ('SMTP', 'UNIPUSH', 'WEBHOOK'):
            self.assertIn(f'NOTIFICATION_DEFAULT_{plugin}_BOOTSTRAP: "true"', self.compose)
        self.assertNotIn('NOTIFICATION_DEFAULT_DINGTALK_BOOTSTRAP', self.compose)
        self.assertNotIn('NOTIFICATION_DEFAULT_ALIYUNSMS_BOOTSTRAP', self.compose)
        self.assertIn('TP_INSTALL_PLUGIN: aliyunsms', self.compose)
        self.assertIn('TP_INSTALL_PLUGIN: wecom', self.compose)
        self.assertIn('notification_wecom_installer:/state', self.compose)
        self.assertIn('https://notification-wecom:5443', self.compose)
        self.assertIn('NOTIFICATION_INSTALL_SOCKET: /ipc/install.sock', self.compose)
        self.assertIn('NOTIFICATION_SOURCE_BRIDGE_ENABLED=true', self.compose)
        self.assertIn('TP_NOTIFICATION_URL: https://frontend:8443', self.compose)

    def test_installer_stages_only_reviewed_binary_sms_key(self):
        import importlib.util
        import tempfile
        from unittest.mock import patch

        spec = importlib.util.spec_from_file_location('notification_updater', ROOT / 'config/native/update.py')
        updater = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(updater)
        key = 'config/native/aliyunsms-publisher.pub'
        for platform in ('posix', 'windows'):
            with tempfile.TemporaryDirectory() as temp, patch.object(updater, 'render_with_fallback'):
                op = updater.Transaction(Path(temp), platform=platform)
                self.assertIn(key, dict(op.artifacts))
                op.validate(ROOT, None)
                stage = Path(temp) / 'test-stage'
                for name, _ in op.artifacts:
                    dest = stage / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(b'x' * 32 if name == key else (ROOT / name).read_bytes())
                with self.assertRaisesRegex(updater.UpdateError, 'aliyunsms-publisher'):
                    op.validate(stage, None)

    def test_installer_rejects_replaced_wecom_publisher(self):
        import importlib.util
        import tempfile
        import hashlib
        from unittest.mock import patch

        spec = importlib.util.spec_from_file_location('wecom_notification_updater', ROOT / 'config/native/update.py')
        updater = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(updater)
        key = 'config/native/wecom-publisher.pub'
        for platform in ('posix', 'windows'):
            with tempfile.TemporaryDirectory() as temp, patch.object(updater, 'render_with_fallback'):
                op = updater.Transaction(Path(temp), platform=platform)
                self.assertIn(key, dict(op.artifacts))
                op.validate(ROOT, None)
                stage = Path(temp) / 'test-stage'
                for name, _ in op.artifacts:
                    dest = stage / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(b'x' * 32 if name == key else (ROOT / name).read_bytes())
                with self.assertRaisesRegex(updater.UpdateError, 'wecom-publisher'):
                    op.validate(stage, None)
        digest = hashlib.sha256((ROOT / 'config/native/update.py').read_bytes()).hexdigest()
        for entry in ('install.bash', 'install.core.ps1', 'upgrade.sh', 'upgrade.ps1'):
            self.assertIn(digest, (ROOT / entry).read_text())
