"""Offline contract tests. No Docker credentials, networks or engines."""

import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


class Takeover(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name).resolve()
        tools = Path(__file__).resolve().parent
        (self.path / "tools").mkdir()
        for n in ["takeover.py", "port_bridge.py", "catchup.py"]:
            (self.path / "tools" / n).write_bytes((tools / n).read_bytes())
        (self.path / "images.json").write_text(
            '{"ids":{"python:3.12-alpine":["fixture"]}}'
        )
        spec = importlib.util.spec_from_file_location(
            "takeover", self.path / "tools/takeover.py"
        )
        self.m = importlib.util.module_from_spec(spec)
        with patch.object(
            sys, "path", [str(tools.parent / "config/native"), *sys.path]
        ):
            spec.loader.exec_module(self.m)
        self.m.WORK = self.path / ".upgrade-1411"
        self.m.WORK.mkdir()

    def test_ports(self):
        m = self.m
        ports = {str(p) + "/tcp": [dict(HostPort=str(p), HostIp="")] for p in m.PORTS}
        self.assertEqual(len(m.bindings(ports)), 9)
        ports["5432/tcp"][0]["HostIp"] = "::"
        with self.assertRaises(RuntimeError):
            m.bindings(ports)
        ports.pop("5432/tcp")
        with self.assertRaises(RuntimeError):
            m.bindings(ports)

    def test_deadline(self):
        with patch.object(self.m.time, "monotonic", return_value=31):
            self.assertEqual(self.m.clock(26), 5000)
            with self.assertRaises(TimeoutError):
                self.m.clock(1)

    def test_retirement(self):
        m = self.m
        cfg = self.path / "docker-compose.yml"
        cfg.write_bytes(b"services: {}")
        s = dict(config=m.config_digest(self.path))
        m.retire(self.path, s)
        m.retire(self.path, s)
        self.assertEqual((m.WORK / "original.yml").read_bytes(), b"services: {}")
        self.assertEqual(cfg.read_bytes(), m.GUARD)
        with self.assertRaises(RuntimeError):
            m.own(s, self.path)

    def test_no_reopen_after_grant(self):
        m = self.m
        (m.WORK / "grant").write_text("committed")
        with patch.object(m, "own"), patch.object(m, "docker") as docker:
            with self.assertRaises(RuntimeError):
                m.reopen(self.path, {})
            docker.assert_not_called()

    def test_tenant_alias_rejected(self):
        c = self.m.c
        with patch.object(c, "db", return_value="tenant1\n" + c.canonical("tenant1")):
            with self.assertRaises(RuntimeError):
                c.valid_tenants("fixture")

    def test_unrelated_container(self):
        m = self.m
        (self.path / "docker-compose.yml").write_bytes(b"services: {}")
        (self.path / "SHA256SUMS").write_bytes(b"test")
        s = dict(
            source=str(self.path),
            release=m.digest(self.path / "SHA256SUMS"),
            config=m.config_digest(self.path),
            project="example",
            old={"postgres": "other"},
        )
        with (
            patch.object(
                m,
                "installation",
                return_value=("example", {"postgres": "pinned"}, {}, {}, {}),
            ),
            patch.object(m, "docker") as docker,
        ):
            with self.assertRaises(RuntimeError):
                m.reopen(self.path, s)
            docker.assert_not_called()

    def test_final_history_mismatch(self):
        with self.assertRaises(RuntimeError):
            self.m.verify_history((10, "a"), (10, "b"))

    def test_stale_files(self):
        with patch.object(self.m, "protected_files", return_value="other"):
            with self.assertRaises(RuntimeError):
                self.m.check_files(dict(files="pinned"))

    def test_unknown_table(self):
        with patch.object(self.m.c, "baseline", return_value=["drift"]):
            with self.assertRaises(RuntimeError):
                self.m.compare(dict(baseline=["original"]), "pg")

    def test_unsealed_redis(self):
        m = self.m
        s = dict(
            old={"redis": "r", "postgres": "p", "app": "a"},
            project="fixture",
            entry=None,
        )
        with (
            patch.object(m, "docker"),
            patch.object(
                m,
                "inspect",
                return_value=[dict(NetworkSettings=dict(Networks={"outside": {}}))],
            ),
            patch.object(m, "sessions") as archive,
        ):
            with self.assertRaises(RuntimeError):
                m.pause_writers(s, None)
            archive.assert_not_called()

    def test_grant_required_for_management(self):
        with patch.object(self.m, "docker") as docker:
            with self.assertRaises(RuntimeError):
                self.m.manage(self.path, dict(phase="prepared"), "--restart")
            docker.assert_not_called()
