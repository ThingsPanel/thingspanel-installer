"""Static regression for the existing native HTTP proxy routing/auth boundary."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]

class MetadataOperationRouteTest(unittest.TestCase):
    def setUp(self):
        text = (ROOT / "niginx.conf").read_text()
        rules = re.findall(r"(?m)^\s*location ~ (\^/api/v2/[^ ]+) \{\n([^}]+)\n\s*\}", text)
        native = [(pattern, block) for pattern, block in rules if "thing-models" in pattern]
        self.assertEqual(len(native), 1)
        self.pattern, self.block = native[0]
        self.text = text

    def test_native_operation_path_forwards_original_authorization(self):
        operation = "/api/v2/metadata-operations/12345678-1234-1234-1234-123456789abc"
        for path in (operation, "/api/v2/device-groups", "/api/v2/devices/device-id"):
            self.assertIsNotNone(re.match(self.pattern, path))
        self.assertIn("proxy_pass http://encore-api:14000;", self.block)
        self.assertIn("proxy_set_header Host $http_host;", self.block)
        self.assertIn("proxy_set_header Authorization $http_authorization;", self.block)
        self.assertNotIn("proxy_set_header Authorization ", self.block.replace("proxy_set_header Authorization $http_authorization;", ""))

    def test_no_broad_prefix_or_secret_route(self):
        for path in ("/api/v2/metadata-operations-extra/id", "/api/v2/metadata-operation/id",
                     "/api/v2/internal/metadata-operations/id", "/internal/metadata-operations",
                     "/api/v2/device-groups-foreign/id"):
            self.assertIsNone(re.match(self.pattern, path), path)
        self.assertIn("location /api {\n            proxy_pass  http://backend:9999;", self.text)
        self.assertIn("location ^~ /automation-core/internal/ { return 404; }", self.text)
        self.assertIn("proxy_pass http://notification-core:18091;", self.text)

if __name__ == "__main__":
    unittest.main()
