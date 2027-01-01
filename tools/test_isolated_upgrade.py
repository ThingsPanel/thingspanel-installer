"""Contract checks use no daemon, credentials, network or installed project."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config.native import isolated as lane

ROOT = Path(__file__).resolve().parents[1]


class Upgrade(unittest.TestCase):
    def test_tick_diagnostics_redact_transport(self):
        for text, category in (
            ("HTTP/1.1 401 Unauthorized", "authorization"),
            ("HTTP/1.1 404 Not Found", "http4xx"),
            ("HTTP/1.1 503 unavailable", "http5xx"),
            ("connection timed out", "timeout"),
            ("bad address", "dns"),
            ("Connection refused", "refused"),
            ("lost", "transport_or_unknown"),
        ):
            with tempfile.TemporaryDirectory() as d:
                wget = Path(d) / "wget"
                wget.write_text(
                    '#!/bin/sh\necho "$TP_AUTOMATION_SERVICE_TOKEN $ERROR" >&2\nexit 8\n'
                )
                wget.chmod(0o700)
                cmd = subprocess.run(
                    ["/bin/sh", ROOT / "config/native/tick.sh"],
                    env=dict(
                        PATH=d,
                        ERROR=text,
                        TP_AUTOMATION_SERVICE_TOKEN="redact-me",
                        TP_SOURCE_DEPLOYMENT_ID="synthetic",
                    ),
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                self.assertEqual(
                    (cmd.returncode, cmd.stdout, cmd.stderr),
                    (
                        1,
                        "",
                        f"Automation scheduler request failed category={category} wget_exit=8\n",
                    ),
                )

    def test_signed_plan_requires_independent_pin_and_unchanged_body(self):
        import hashlib

        from config.native.release_manifest import ManifestError
        from tools import check_signed_plan as signed

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            secret = root / "key"
            pub = root / "pub"
            plan = root / "plan.json"
            sig = root / "sig"
            plan.write_bytes(b'{"delivery":false}')
            subprocess.run(
                [
                    "openssl",
                    "ecparam",
                    "-name",
                    "prime256v1",
                    "-genkey",
                    "-noout",
                    "-out",
                    secret,
                ],
                check=True,
            )
            subprocess.run(
                ["openssl", "pkey", "-in", secret, "-pubout", "-out", pub], check=True
            )
            subprocess.run(
                ["openssl", "dgst", "-sha256", "-sign", secret, "-out", sig, plan],
                check=True,
            )
            pin = hashlib.sha256(pub.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                signed.run("recover", root, sig, pub, "0" * 64)
            with patch.object(signed, "subprocess", wraps=subprocess) as proc:
                proc.run.return_value = None
                signed.run("recover", root, sig, pub, pin)
                self.assertEqual(
                    proc.run.call_args.args[0][-1],
                    hashlib.sha256(plan.read_bytes()).hexdigest(),
                )
                plan.write_bytes(plan.read_bytes() + b" ")
                with self.assertRaises(ManifestError):
                    signed.run("recover", root, sig, pub, pin)
                self.assertEqual(proc.run.call_count, 1)

    def test_recovery_terminal(self):
        from tools.check_upgrade_runtime import terminal_result

        row = dict(
            fire="done",
            run="succeeded",
            linked=True,
            in_time=True,
            wait_only=True,
            steps=1,
            finished=True,
            pending=0,
            budget=False,
        )
        self.assertEqual(terminal_result([row]), "completed")
        expired = dict(row, fire="skipped", run="expired", budget=True, steps=0)
        self.assertEqual(terminal_result([expired]), "expired_without_execution")
        for rows in (
            [],
            [row, row],
            [dict(row, linked=False)],
            [dict(row, in_time=False)],
            [dict(row, wait_only=False)],
            [dict(row, pending=1)],
            [dict(row, finished=False)],
            [dict(expired, steps=1)],
            [dict(expired, budget=False)],
            [dict(row, run="accepted")],
        ):
            with self.assertRaises(RuntimeError):
                terminal_result(rows)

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
            env = dict(
                PATH=tmp + ":" + os.environ["PATH"],
                MARK=str(marker),
                TP_RELEASE_TRUST_ROOT=str(root / "upgrade.sh"),
            )
            result = subprocess.run(
                ["bash", root / "upgrade.sh", "v1.4.11"],
                env=env,
                capture_output=True,
                timeout=30,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(marker.exists())
            self.assertIn(
                "当前 Compose", result.stdout.decode() + result.stderr.decode()
            )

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


@unittest.skipUnless(os.name == "posix", "Linux installer")
class InstallerLocks(unittest.TestCase):
    def test_existing_update_lock_blocks_before_download(self):
        from config.native import update

        with tempfile.TemporaryDirectory() as tmp:
            txn = update.Transaction(tmp, downloader=lambda *a: self.fail("download"))
            self.assertIn(("config/native/isolated.py", 0o644), txn.artifacts)
            with update.update_lock(txn.state):
                for recovery in (False, True):
                    with self.assertRaisesRegex(
                        update.UpdateError, "operation is active"
                    ):
                        txn.run("", recovery_only=recovery)
            with update.update_lock(txn.state):
                self.assertFalse(txn.journal.exists())
            windows = update.Transaction(tmp, platform="windows")
            self.assertNotIn("config/native/isolated.py", dict(windows.artifacts))

    def test_job_lock_blocks_before_state_read(self):
        import fcntl

        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp).resolve()
            fd = os.open(job, os.O_RDONLY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                result = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        "-c",
                        "from config.native import isolated as lane; import sys; lane.main('.', 'a'*64, ['status', sys.argv[1]])",
                        str(job),
                    ],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("BlockingIOError", result.stderr)
            finally:
                os.close(fd)

    def test_rendered_and_running_images(self):
        import re
        from unittest.mock import patch

        guard = (
            (ROOT / "upgrade.sh")
            .read_text()
            .split("<<'GUARD'", 1)[1]
            .split("\n", 1)[1]
            .split("\nGUARD", 1)[0]
        )
        doc = lane.yaml.safe_load((ROOT / "docker-compose.yml").read_bytes())
        services = {
            name: {"image": re.sub(r"^\$\{.*?:-(.*)\}$", r"\1", spec["image"])}
            for name, spec in doc["services"].items()
        }
        config = {"name": "fixture", "services": services}
        items = [
            {
                "Config": {
                    "Labels": {
                        "com.docker.compose.project": "fixture",
                        "com.docker.compose.service": name,
                    },
                    "Image": svc["image"],
                }
            }
            for name, svc in services.items()
        ]

        for item in items:
            item["Image"] = item["Config"]["Image"]

        def simulate(*args, **kwargs):
            command = args[0][1:]
            if command == ["compose", "config", "--format", "json"]:
                return json.dumps(config).encode()
            if command == ["compose", "ps", "-aq"]:
                return b"fixture"
            if command[:2] == ["image", "inspect"]:
                return json.dumps(
                    [
                        {"Id": k, "RepoDigests": [k.split(":")[0] + "@" + lane.PINS[k]]}
                        for k in command[2:]
                    ]
                ).encode()
            if command == ["inspect", "fixture"]:
                return json.dumps(items).encode()
            raise AssertionError("unexpected call")

        with (
            patch.object(subprocess, "check_output", simulate),
            patch.object(sys, "argv", ["-", os.getcwd()]),
        ):
            exec(guard, {})
            original = services["backend"]["image"]
            services["backend"]["image"] = original.replace("v1.4.11", "v1.4.9")
            with self.assertRaises(SystemExit):
                exec(guard, {})
            services["backend"]["image"] = original
            items[0]["Config"]["Image"] = "different"
            with self.assertRaises(SystemExit):
                exec(guard, {})
            items.pop(0)
            with self.assertRaises(SystemExit):
                exec(guard, {})

    def test_scheduler_recovery_is_narrow(self):
        item = dict(
            State=dict(Status="exited", ExitCode=1, OOMKilled=False),
            Config=dict(Entrypoint=["/bin/sh", "/run/config/tick.sh"]),
            NetworkSettings=dict(Networks={"test_thingspanel_network": {}}),
        )
        containers = {"automation-scheduler": item}
        self.assertTrue(lane.scheduler_recoverable(containers, "test"))
        self.assertFalse(lane.scheduler_recoverable(containers, "other"))
        self.assertFalse(
            lane.scheduler_recoverable(dict(containers, backend=item), "test")
        )
        item["State"]["ExitCode"] = 137
        self.assertFalse(lane.scheduler_recoverable(containers, "test"))
        item["State"].update(ExitCode=1, OOMKilled=True)
        self.assertFalse(lane.scheduler_recoverable(containers, "test"))

    def test_fresh_linux_entry_retains_port_arguments(self):
        script = (ROOT / "install.bash").read_text().rsplit('main "$@"', 1)[0]
        script += "\n" + "\n".join(
            name + "() { :; }"
            for name in (
                "print_banner",
                "check_os",
                "ensure_linux_dependencies",
                "check_docker",
                "check_existing_thingsvis_database",
                "check_ports",
                "check_memory",
                "ensure_install_dir_access",
                "setup_directories",
                "print_success",
            )
        )
        script += '\nrun_safe_update() { echo "$HTTP_PORT $MQTT_PORT"; }\nmain "$@"\n'
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                ["bash", "-c", script],
                capture_output=True,
                text=True,
                env=dict(
                    PATH=os.environ["PATH"],
                    INSTALL_DIR=tmp,
                    HTTP_PORT="18080",
                    MQTT_PORT="11883",
                ),
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), "18080 11883")

    def test_unsigned_maintenance_stops_before_rendering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("curl", "wget", "docker"):
                command = root / name
                command.write_text('#!/bin/sh\ntouch "$MARK"\nexit 1\n')
                command.chmod(0o700)
            result = subprocess.run(
                ["bash", ROOT / "upgrade.sh", "v1.4.11"],
                capture_output=True,
                env=dict(
                    PATH=tmp + ":" + os.environ["PATH"], MARK=str(root / "marker")
                ),
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("公钥", result.stdout.decode() + result.stderr.decode())
            self.assertFalse((root / "marker").exists())

    def test_default_plugin_status_gate(self):
        import io
        from unittest.mock import Mock

        a = lane.PROBE.index(
            "if mode!='seed':", lane.PROBE.index("assert call('user/detail')")
        )
        b = lane.PROBE.index("old=call(", a)
        code = lane.PROBE[a:b]
        expected = [
            "thingspanel.smtp",
            "thingspanel.legacywebhook",
            "thingspanel.unipush",
        ]
        for statuses, ok in [
            (["healthy", "unconfigured", "healthy"], True),
            (["unhealthy"] * 3, False),
            (["healthy"] * 2, False),
            (["unknown"] * 3, False),
        ]:
            items = [dict(pluginId=k, health=v) for k, v in zip(expected, statuses)]
            client = Mock()
            client.open.side_effect = lambda *a, **kw: io.BytesIO(
                json.dumps({"data": {"items": items}}).encode()
            )
            args = dict(
                json=json,
                mode="check",
                client=client,
                time=Mock(),
                u=Mock(),
                headers={},
            )
            if ok:
                exec(code, args)
            else:
                with self.assertRaisesRegex(RuntimeError, "plugin health"):
                    exec(code, args)

    def test_status_never_conflates_installation_with_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp)
            state = dict(plan="a" * 64, phase="verified", delivery=False)
            self.assertEqual(
                lane.inspection_status(job, state)["business_acceptance"], "blocked"
            )
            (job / "runtime-1.jsonl").write_text(
                json.dumps({"plan": state["plan"]}) + "\n"
            )
            (job / "runtime-2.jsonl").write_text(
                json.dumps({"plan": state["plan"]})
                + "\n"
                + json.dumps({"check": "passed"})
                + "\n"
            )
            (job / "runtime-3.jsonl").write_text("{")
            combined = lane.inspection_status(job, state)
            self.assertEqual(combined["runtime_attempts"], 3)
            self.assertEqual(combined["incomplete_or_failed"], 2)
            self.assertFalse(combined["delivery"])
            self.assertEqual(combined["business_acceptance"], "blocked")
