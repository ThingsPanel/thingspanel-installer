import contextlib
import importlib.util
import io
import json
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import Mock, patch


spec = importlib.util.spec_from_file_location(
    'installer_update', Path(__file__).resolve().parents[1] / 'config/native/update.py')
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)


class InstallerPullTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / '.env').write_text('')
        self.images = {'backend': 'backend:v1', 'adapter': 'backend:v1', 'broker': 'broker:v1'}
        self.cache = {'backend:v1': 'old-id'}
        self.transaction = Mock()
        self.transaction.load.return_value = {'pulled_images': {}}
        self.pulls = []

    def docker(self, args, root):
        if args[1] == 'compose':
            return json.dumps({'services': {k: {'image': v} for k, v in self.images.items()}}).encode()
        if args[-1] not in self.cache:
            raise update.UpdateError('absent')
        return self.cache[args[-1]].encode()

    def pull(self, root, image):
        self.pulls.append(image)
        self.cache[image] = 'new-id'

    def test_alpine_uses_verified_index_and_restores_compose_name(self):
        for first in (CompletedProcess([], 0), update.subprocess.TimeoutExpired('docker', 75),
                      CompletedProcess([], 1, stderr=b'unauthorized: mirror')):
            with patch.object(update.subprocess, 'run', side_effect=[first, CompletedProcess([], 0)]) as pull, \
                    patch.object(update, 'run_command') as tag:
                update.pull_registry_image(self.root, 'alpine:3.21')
                registries = ['docker.m.daocloud.io']
                if isinstance(first, Exception) or first.returncode:
                    registries.append('docker.io')
                sources = [r + '/library/alpine@' + update.ALPINE_INDEX for r in registries]
                self.assertEqual([c.args[0] for c in pull.call_args_list],
                                 [['docker', 'pull', source] for source in sources])
                tag.assert_called_once_with(['docker', 'tag', sources[-1], 'alpine:3.21'], self.root)

    def test_alpine_failure_never_retags(self):
        for error, attempts in ((b'no space left on device', 1), (b'network unavailable', 2)):
            with patch.object(update.subprocess, 'run', return_value=CompletedProcess([], 1, stderr=error)) as pull, \
                    patch.object(update, 'run_command') as tag, self.assertRaises(update.UpdateError):
                try:
                    update.pull_registry_image(self.root, 'alpine:3.21')
                finally:
                    self.assertEqual(pull.call_count, attempts)
                    tag.assert_not_called()

    def prepare(self, pull=None):
        with patch.object(update, 'run_command', self.docker), patch.object(
                update, 'pull_registry_image', pull or self.pull):
            update.pull_service_images(self.root, transaction=self.transaction)

    def test_interrupted_refresh_resumes_only_unfinished_or_retagged_images(self):
        def interrupt(root, image):
            if image == 'broker:v1':
                raise update.UpdateError('offline')
            self.pull(root, image)
        with self.assertRaises(update.UpdateError):
            self.prepare(interrupt)
        self.assertEqual(self.transaction.load()['pulled_images'], {'backend:v1': 'new-id'})
        self.prepare()
        self.assertEqual(self.pulls, ['backend:v1', 'broker:v1'])
        self.cache['backend:v1'] = 'replaced'
        self.prepare()
        self.assertEqual(self.pulls[-1], 'backend:v1')

    def test_old_journal_pulls_only_missing_services(self):
        self.transaction.load.return_value = {'phase': 'activation_started'}
        self.prepare()
        self.assertEqual(self.pulls, ['broker:v1'])

    def test_pin_mismatch_stops_before_registry(self):
        (self.root / '.env').write_text('TP_BACKEND_IMAGE=backend:v1\nTP_BACKEND_LOCAL_IMAGE_ID=sha256:' + 'a' * 64)
        with self.assertRaisesRegex(update.UpdateError, 'identity differs'):
            self.prepare()
        self.assertEqual(self.pulls, [])

    def test_registry_reset_then_success(self):
        with patch.object(update.subprocess, 'run', side_effect=[
                CompletedProcess([], 1, stderr=b'connection reset by peer'), CompletedProcess([], 0)
        ]) as run, patch.object(update.time, 'sleep') as sleep:
            update.pull_registry_image(self.root, 'broker:v1')
        self.assertEqual(run.call_count, 2)
        sleep.assert_called_once_with(3)

    def test_exhausted_registry_failure_hides_signed_urls(self):
        with patch.object(update.subprocess, 'run', return_value=CompletedProcess(
                [], 1, stderr=b'timeout https://example.test/?token=private')) as run, patch.object(update.time, 'sleep'):
            with contextlib.redirect_stdout(io.StringIO()) as output, self.assertRaisesRegex(
                    update.UpdateError, 'broker:v1 after 6 attempts') as error:
                update.pull_registry_image(self.root, 'broker:v1')
        self.assertEqual(run.call_count, 6)
        self.assertNotIn('private', output.getvalue() + str(error.exception))
