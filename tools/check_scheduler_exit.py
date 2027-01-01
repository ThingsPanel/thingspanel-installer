"""Exercise the actual scheduler script as PID 1 without any network access."""

import json
import os
from pathlib import Path
import secrets
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-go@sha256:a01dae111e1e8cb07ea119e4609e59bb16655115cee2a763de10797bdd0d9059"


def docker(*args):
    return subprocess.check_output(
        ["docker", *args], timeout=180, stderr=subprocess.PIPE, text=True
    ).strip()


def main():
    if os.getenv("DOCKER_HOST") or not docker(
        "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
    ).startswith("unix:///"):
        raise RuntimeError("local context required")
    script = ROOT / "config/native/tick.sh"
    if script.is_symlink() or not script.is_file():
        raise RuntimeError("missing scheduler")
    fixture = """mkdir /tmp/bin
printf '#!/bin/sh\\necho tick >>/tmp/requests\\nexit 0\\n' >/tmp/bin/wget
chmod 700 /tmp/bin/wget
export PATH=/tmp/bin:$PATH TP_AUTOMATION_SERVICE_TOKEN=unused TP_SOURCE_DEPLOYMENT_ID=synthetic
exec /bin/sh /run/config/tick.sh"""
    container = docker(
        "create",
        "--pull",
        "never",
        "--network",
        "none",
        "--label",
        "scheduler-check=" + secrets.token_hex(10),
        "--no-healthcheck",
        "--mount",
        "type=bind,src=" + str(script) + ",dst=/run/config/tick.sh,readonly",
        "--entrypoint",
        "/bin/sh",
        IMAGE,
        "-ec",
        fixture,
    )
    try:
        docker("start", container)
        docker(
            "exec",
            container,
            "sh",
            "-ec",
            "for i in 1 2 3 4 5; do test ! -e /tmp/last-tick-ok || exit 0; sleep 1; done; exit 1",
        )
        start = time.monotonic()
        docker("stop", "-t", "12", container)
        state = json.loads(docker("inspect", "--format", "{{json .State}}", container))
        print(
            json.dumps(
                dict(
                    exit=state["ExitCode"],
                    oom=state["OOMKilled"],
                    elapsed=round(time.monotonic() - start, 3),
                    network="none",
                )
            ),
            flush=True,
        )
        if state["ExitCode"] != 0 or state["OOMKilled"]:
            raise RuntimeError("scheduler did not drain")
    finally:
        docker("rm", "-fv", container)


if __name__ == "__main__":
    main()
