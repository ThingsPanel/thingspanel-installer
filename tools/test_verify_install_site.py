import unittest
from pathlib import Path
from verify_install_site import check


class SiteTests(unittest.TestCase):
    def test_release(self):
        root = Path(__file__).resolve().parents[1]
        read = lambda name: (root / name).read_bytes()
        self.assertEqual(check(root, read), [])
        self.assertEqual(check(root, lambda n: b"old" if n == "VERSION" else read(n)), ["VERSION"])

        self.assertEqual(check(root, lambda n: b"old" if n == "niginx.conf" else read(n)), ["niginx.conf"])

        helper = "config/native/isolated.py"
        self.assertEqual(check(root, lambda n: b"old" if n == helper else read(n)), [helper])

        def timeout(name):
            if name == "docker-compose.yml":
                raise TimeoutError()
            return read(name)
        self.assertEqual(check(root, timeout), ["docker-compose.yml"])
