"""Network interruption checks for the public installer. No Docker or network needed."""
import hashlib
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('tp_download_test', ROOT / 'config/native/update.py')
update = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(update)


class DownloadRetries(unittest.TestCase):
    def test_all_entrypoints_pin_the_same_updater(self):
        digest = hashlib.sha256(Path(SPEC.origin).read_bytes()).hexdigest()
        for file in ['install.bash', 'upgrade.sh', 'install.core.ps1', 'upgrade.ps1']:
            self.assertIn(digest, (ROOT / file).read_text(), file)

    def test_interrupted_download_is_discarded_before_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'config'
            dest.write_bytes(b'previous')
            failures = [True, True, False]

            def fetch(url, partial):
                self.assertFalse(partial.exists())
                self.assertEqual(dest.read_bytes(), b'previous')
                partial.write_bytes(b'part')
                if failures.pop(0):
                    raise ConnectionResetError()
                partial.write_bytes(b'complete')

            with patch.object(update, 'download_once', fetch), patch.object(update.time, 'sleep') as delay:
                update.download('https://example.invalid/config', dest)
            self.assertEqual(delay.call_count, 2)
            self.assertEqual(dest.read_bytes(), b'complete')
            self.assertEqual(list(dest.parent.iterdir()), [dest])

    def test_exhaustion_preserves_prior_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'config'
            dest.write_bytes(b'prior')
            with patch.object(update, 'download_once', side_effect=TimeoutError()) as fetch, \
                    patch.object(update.time, 'sleep'), self.assertRaises(update.UpdateError):
                update.download('https://example.invalid/file', dest)
            self.assertEqual(fetch.call_count, 6)
            self.assertEqual(dest.read_bytes(), b'prior')
            self.assertEqual(list(dest.parent.iterdir()), [dest])

    def test_access_denied_does_not_retry(self):
        with patch.object(update.time, 'sleep') as delay, self.assertRaises(update.UpdateError):
            def reject():
                raise urllib.error.HTTPError('https://example.invalid/file', 403, 'no', {}, None)
            update.retry_transfer(reject)
        delay.assert_not_called()

    def test_shell_wrapper_retries_without_running_half_a_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for binary in ('sh', 'bash', 'mv', 'rm', 'mktemp', 'true'):
                import shutil
                (d / binary).symlink_to(shutil.which(binary))
            (d / 'sleep').symlink_to(d / 'true')
            for client in ('curl', 'wget'):
                script = d / client
                script.write_text("""#!/bin/sh
while [ "$1" != '-o' ] && [ "$1" != '-O' ]; do shift; done
if [ ! -e failed ]; then
  echo 'echo bad > ran' > "$2"
  : > failed
  exit 35
fi
echo 'echo ok >> ran' > "$2"
""")
                script.chmod(0o700)
                subprocess.run([d / 'sh', ROOT / 'install.sh'], cwd=d, check=True,
                               env={'PATH': str(d), 'TMPDIR': str(d)}, timeout=5)
                self.assertEqual((d / 'ran').read_text(), 'ok\n')
                for f in [script, d / 'failed', d / 'ran']:
                    f.unlink()


class CommunityKey(unittest.TestCase):
    def test_key_is_private_unique_and_persistent(self):
        spec = importlib.util.spec_from_file_location('tp_prepare', ROOT / 'config/native/prepare.py')
        prepare = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(prepare)
        with tempfile.TemporaryDirectory() as temp:
            fingerprints = []
            for name in ('one', 'two'):
                prepare.ROOT = Path(temp) / name
                prepare.CONFIG = prepare.ROOT / 'config/native'
                prepare.CONFIG.mkdir(parents=True)
                prepare.configure_community_key()
                key = prepare.CONFIG / 'community-login.pem'
                fingerprints.append(hashlib.sha256(key.read_bytes()).digest())
                self.assertEqual(key.stat().st_mode & 0o777, 0o600)
                prepare.configure_community_key()
                self.assertEqual(hashlib.sha256(key.read_bytes()).digest(), fingerprints[-1])
                key.write_text('invalid')
                with self.assertRaises(RuntimeError):
                    prepare.configure_community_key()
                self.assertEqual(key.read_text(), 'invalid')
            self.assertNotEqual(*fingerprints)

class LinuxDependencies(unittest.TestCase):
    def simulate(self, files, existing=False, uid=0):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            if existing:
                (base / 'docker-compose.yml').write_text('image: thingspanel-vue:v1.4.10')
            for filename in files:
                script = base / filename
                script.write_text('#!/bin/sh\nexit 0\n')
                script.chmod(0o755)
            source = (ROOT / 'install.bash').read_text().split('# ── 主流程')[0]
            result = subprocess.run(['/bin/bash', '-c', source + """
FAKE_UID=$2
OS=Linux
ARCH=x86_64
INSTALL_DIR=$1
id() { echo "$FAKE_UID"; }
grep() { /usr/bin/grep "$@"; }
run_privileged() { echo "$@"; }
apt-cache() { echo "  Candidate: 2.27.1"; }
PATH=$1
ensure_linux_dependencies
""", 'test', temp, str(uid)], text=True, capture_output=True)
            return result

    def test_clean_apt_host(self):
        result = self.simulate(['apt-get'])
        self.assertEqual(result.returncode, 0, result.stderr)
        for pkg in ['python3', 'openssl', 'docker-ce', 'docker-compose-plugin', 'enable --now docker']:
            self.assertIn(pkg, result.stdout)

    def test_no_changes_to_working_engine(self):
        result = self.simulate(['python3', 'openssl', 'docker'])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('install -y', result.stdout)

    def test_stop_before_changing_stable(self):
        result = self.simulate(['apt-get'], True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('已有其他版本', result.stderr)
        self.assertNotIn('install -y', result.stdout)

    def test_linux_service_keys_require_privilege_even_when_directory_is_writable(self):
        result = self.simulate(['python3', 'openssl', 'docker', 'sudo'], uid=1001)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('-v', result.stdout)
        denied = self.simulate(['python3', 'openssl', 'docker'], uid=1001)
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn('sudo', denied.stderr)
