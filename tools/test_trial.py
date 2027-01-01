"""No daemon or installation required."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class Trial(unittest.TestCase):
    def setUp(self):
        import sys

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        (base / "images.json").write_text('{"ids":{}, "pins":{}}')
        (base / "tools").mkdir()
        path = base / "tools/trial.py"
        path.write_bytes(Path(__file__).with_name("trial.py").read_bytes())
        spec = importlib.util.spec_from_file_location("lab", path)
        self.m = importlib.util.module_from_spec(spec)
        with patch.object(
            sys,
            "path",
            [str(Path(__file__).resolve().parents[1] / "config/native"), *sys.path],
        ):
            spec.loader.exec_module(self.m)
        self.m.HOME.mkdir()
        self.state = dict(
            project="t07web" + "0" * 16, old={"postgres": "local"}, phase="fencing"
        )

    def test_other_container_excluded_before_recovery(self):
        m = self.m
        with (
            patch.object(m, "members", return_value={"postgres": "different"}),
            patch.object(m, "docker") as cmd,
        ):
            with self.assertRaises(RuntimeError):
                m.resume_old(self.state, "staged")
            cmd.assert_not_called()

    def test_old_route_does_not_resume_after_grant(self):
        m = self.m
        (m.HOME / "granted").write_text("grant")
        with (
            patch.object(m, "members", return_value=self.state["old"]),
            patch.object(m, "docker") as cmd,
        ):
            with self.assertRaises(RuntimeError):
                m.resume_old(self.state, "staged")
            cmd.assert_not_called()

    def test_bad_paths(self):
        for bad in ("..", "round-a", "/", "round-" + "0" * 12 + "/sub"):
            with self.assertRaises(RuntimeError):
                self.m.paths({"run": bad})

    def test_drift_preserves_old(self):
        m = self.m
        self.state.update(baseline=["a"])
        with patch.object(m, "snapshot", return_value=["b"]):
            with self.assertRaises(RuntimeError):
                m.drift(self.state)
        self.assertEqual(m.read(m.HOME)["phase"], "changed")

    def test_deadline(self):
        with patch.object(
            self.m.time, "monotonic", side_effect=[5, 29.999, 30, 30.001]
        ):
            self.assertEqual(self.m.elapsed(0), 5000)
            self.assertLess(self.m.elapsed(0), 30000)
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    self.m.elapsed(0)

    def test_freeze_after_grant(self):
        m = self.m
        self.state.update(
            new_project="t07ce" + "1" * 16,
            new={"postgres": "target"},
            baseline=["a"],
            plan="test",
        )
        from contextlib import ExitStack

        with ExitStack() as ctx:
            for name, val in [
                ("members", self.state["new"]),
                (
                    "read",
                    dict(
                        project=self.state["new_project"], phase="verified", plan="test"
                    ),
                ),
                ("digest", "test"),
                ("fence_and_scan", (["a"], "ok")),
                ("snapshot", ["a"]),
                ("sealed", True),
                ("docker", ""),
                ("db", ""),
                ("validate_old", "local"),
                ("history", "ok"),
            ]:
                ctx.enter_context(patch.object(m, name, return_value=val))
            reactivated = ctx.enter_context(patch.object(m, "resume_old"))
            ctx.enter_context(
                patch.object(m, "elapsed", side_effect=[1000, RuntimeError("deadline")])
            )
            with self.assertRaisesRegex(RuntimeError, "deadline"):
                m.switch(self.state)
            reactivated.assert_not_called()
            self.assertEqual(self.state["phase"], "frozen")
