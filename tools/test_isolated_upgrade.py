"""Contract checks use no daemon, credentials, network or installed project."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config.native import isolated as lane

ROOT = Path(__file__).resolve().parents[1]


class Upgrade(unittest.TestCase):
    def test_pins(self):
        for name, pin in lane.FILES.items():
            self.assertEqual(lane.digest(ROOT / name), pin, name)
        self.assertIn(
            lane.digest(ROOT / "config/native/isolated.py"),
            (ROOT / "upgrade.sh").read_text(),
        )

    def test_no_fallback_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            for command in ("curl", "wget", "docker"):
                tool = Path(tmp) / command
                tool.write_text('#!/bin/sh\ntouch "$MARK"\nexit 43\n')
                tool.chmod(0o700)
            marker = Path(tmp) / "called"
            env = dict(
                PATH=tmp + ":" + os.environ["PATH"], MARK=str(marker), INSTALL_DIR=tmp
            )
            for args in [
                [],
                ["--invalid"],
                ["v1.4.11", "extra"],
                ["--isolated-install", "plan", "bad"],
                ["--isolated-docker", "bad", "bad"],
            ]:
                result = subprocess.run(
                    ["bash", ROOT / "upgrade.sh", *args], env=env, capture_output=True
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(marker.exists())
            (Path(tmp) / ".env").touch()
            result = subprocess.run(
                ["bash", ROOT / "install.bash"], env=env, capture_output=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(marker.exists())

    def test_no_mutable_image_or_host_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "docker-compose.yml"
            file.write_bytes((ROOT / file.name).read_bytes())
            old = Path.cwd()
            try:
                os.chdir(tmp)
                lane.topology(lane.PINS)
            finally:
                os.chdir(old)
            doc = lane.yaml.safe_load(file.read_bytes())
            self.assertTrue(doc["networks"]["thingspanel_network"]["internal"])
            self.assertEqual(len(doc["services"]), 20)
            for service in doc["services"].values():
                self.assertFalse(service.get("ports"))
                self.assertNotIn("docker.sock", str(service))
                self.assertEqual(service["pull_policy"], "never")
                self.assertIn("@sha256:", service["image"])
                self.assertEqual(service["restart"], "no")

    def test_untrusted_image(self):
        with patch.object(
            lane, "docker", return_value=json.dumps([dict(RepoDigests=["unknown"])])
        ):
            with self.assertRaisesRegex(RuntimeError, "image mismatch"):
                lane.images()

    def test_existing_source_cannot_fall_through(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "upgrade.sh").write_bytes((ROOT / "upgrade.sh").read_bytes())
            (root / "docker-compose.yml").write_text(
                (ROOT / "docker-compose.yml").read_text().replace("v1.4.11", "v1.4.9")
            )
            config = {
                "services": {
                    "thingsvis-server": {
                        "environment": {
                            "DATABASE_URL": "postgres://postgres:5432/thingsvis"
                        }
                    },
                    "postgres": {},
                    "backend": {
                        "environment": {
                            "GOTP_DB_PSQL_HOST": "postgres",
                            "GOTP_DB_PSQL_PORT": "5432",
                            "GOTP_DB_PSQL_USERNAME": "postgres",
                            "GOTP_DB_PSQL_DBNAME": "ThingsPanel",
                        }
                    },
                }
            }
            (root / "docker").write_text(
                "#!/bin/sh\necho '" + json.dumps(config) + "'\n"
            )
            (root / "docker").chmod(0o700)
            for name in ("curl", "wget"):
                (root / name).write_text('#!/bin/sh\ntouch "$MARK"\nexit 1\n')
                (root / name).chmod(0o700)
            marker = root / "called"
            env = dict(PATH=tmp + ":" + os.environ["PATH"], MARK=str(marker))
            result = subprocess.run(
                ["bash", root / "upgrade.sh", "v1.4.11"],
                env=env,
                capture_output=True,
                timeout=5,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(marker.exists())
            self.assertIn("跨版本", result.stdout.decode() + result.stderr.decode())

    def test_wrong_copy_or_untrusted_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp).resolve()
            pin = "a" * 64
            (job / "manifest.json").write_text("{}")
            with self.assertRaisesRegex(RuntimeError, "manifest drift"):
                lane.source(job, pin)
            (job / "plan.json").write_text("{}")
            (job / "state.json").write_text(json.dumps({"plan": pin}))
            with self.assertRaisesRegex(RuntimeError, "wrong plan"):
                lane.main(ROOT, pin, ["execute", str(job), pin])

    def test_null_list_requires_zero_total(self):
        start = lane.PROBE.index("    def find():")
        end = lane.PROBE.index("    if mode=='write'", start)
        import textwrap

        test = {"user": {"email": "owner@example.invalid"}}
        exec(textwrap.dedent(lane.PROBE[start:end]), test)
        test["call"] = lambda _: dict(list=None, total=0)
        self.assertEqual(test["find"](), [])
        test["call"] = lambda _: dict(list=None, total=1)
        with self.assertRaises(AssertionError):
            test["find"]()
        test["call"] = lambda _: dict(
            list=[
                dict(id="x", authority="TENANT_ADMIN", email="owner@example.invalid")
            ],
            total=1,
        )
        self.assertEqual(test["find"](), ["x"])
