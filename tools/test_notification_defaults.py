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
        self.assertRegex(version, r'^v[0-9]+\.[0-9]+\.[0-9]+(?:\.[0-9]+)?$')
        # Only the reviewed installer patch reuses the preceding platform images.
        image_version = {'v1.4.6.1': 'v1.4.6'}.get(version, version)
        images = re.findall(r'/thingspanel/(thingspanel-[a-z]+):([^}\s]+)', self.compose)
        # The MCP sidecar is independently versioned and may ship between platform releases.
        images = [(name, tag) for name, tag in images if name != 'thingspanel-mcp']
        self.assertEqual({name for name, _ in images}, {
            'thingspanel-go', 'thingspanel-vue', 'thingspanel-encore', 'thingspanel-mosquitto'})
        for name, tag in images:
            expected = 'v1.4.9' if version == 'v1.4.10' and name != 'thingspanel-vue' else image_version
            self.assertEqual(tag, expected, name)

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

    def test_installer_patch_checks_expected_platform_without_allowing_other_mismatches(self):
        import importlib.util
        import tempfile
        from unittest.mock import patch

        spec = importlib.util.spec_from_file_location('pg_ready_updater', ROOT / 'config/native/update.py')
        updater = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(updater)
        image = lambda tag: {'services': {'backend': {'image': 'registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-go:' + tag}}}
        with tempfile.TemporaryDirectory() as temp:
            op = updater.Transaction(Path(temp), platform='posix')
            with patch.object(updater, 'render_with_fallback', return_value=image('v1.4.6')):
                op.validate(ROOT, 'v1.4.6.1')
                for rejected in ('v1.4.5.1', 'v1.4.6.2', 'v1.4.7'):
                    with self.assertRaisesRegex(updater.UpdateError, 'Requested version'):
                        op.validate(ROOT, rejected)
            mixed = image('v1.4.9')
            mixed['services']['frontend'] = {'image': 'mirror/thingspanel-vue:v1.4.10'}
            with patch.object(updater, 'render_with_fallback', return_value=mixed):
                op.validate(ROOT, 'v1.4.10')
                with self.assertRaisesRegex(updater.UpdateError, 'frontend image'):
                    op.validate(ROOT, 'v1.4.9')
                mixed['services']['backend']['image'] = 'mirror/thingspanel-go:v1.4.10'
                with self.assertRaisesRegex(updater.UpdateError, 'backend image'):
                    op.validate(ROOT, 'v1.4.10')
                mixed['services']['frontend']['image'] = 'mirror/thingspanel-vue:v1.4.9'
                with self.assertRaisesRegex(updater.UpdateError, 'frontend image'):
                    op.validate(ROOT, 'v1.4.10')
            with patch.object(updater, 'render_with_fallback', return_value=image('v1.2.12.1')):
                op.validate(ROOT, 'v1.2.12.1')
