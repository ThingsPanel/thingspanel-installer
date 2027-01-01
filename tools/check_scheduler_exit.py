"""Exercise the actual scheduler script as PID 1 without any network access."""

import json
import os
import secrets
import subprocess
import time
from pathlib import Path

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


def restart_policy():
    """Exercise the regular restart policy with a synthetic transport, no network."""
    if os.getenv("DOCKER_HOST") or not docker(
        "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
    ).startswith("unix:///"):
        raise RuntimeError("local Docker required")
    import yaml

    svc = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"][
        "automation-scheduler"
    ]
    if svc["restart"] != "unless-stopped":
        raise RuntimeError("restart policy drift")
    fixture = """mkdir -p /tmp/bin
cat >/tmp/bin/wget <<'SH'
#!/bin/sh
if ! test -e /tmp/first; then
  touch /tmp/first
  echo 'synthetic-secret HTTP/1.1 503 unavailable' >&2
  exit 8
fi
exit 0
SH
chmod 700 /tmp/bin/wget
export PATH=/tmp/bin:$PATH TP_AUTOMATION_SERVICE_TOKEN=synthetic-secret TP_SOURCE_DEPLOYMENT_ID=synthetic
exec /bin/sh /run/config/tick.sh"""
    cid = docker(
        "create",
        "--pull",
        "never",
        "--network",
        "none",
        "--restart",
        svc["restart"],
        "--no-healthcheck",
        "--mount",
        "type=bind,src="
        + str(ROOT / "config/native/tick.sh")
        + ",dst=/run/config/tick.sh,readonly",
        "--entrypoint",
        "/bin/sh",
        IMAGE,
        "-ec",
        fixture,
    )
    try:
        docker("start", cid)
        for _ in range(45):
            state = json.loads(docker("inspect", cid))[0]
            if state["RestartCount"] == 1 and state["State"]["Status"] == "running":
                break
            time.sleep(1)
        else:
            raise RuntimeError("no automatic restart")
        docker("exec", cid, "sh", "-ec", "sleep 2; test -f /tmp/last-tick-ok")
        result = subprocess.run(
            ["docker", "logs", cid],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        if (
            result.stderr.strip()
            != "Automation scheduler request failed category=http5xx wget_exit=8"
            or result.stdout
        ):
            raise RuntimeError("unexpected diagnostic")
        print(
            "network=none transport=fixture http5xx wget_exit=8 restart=1 heartbeat=true"
        )
    finally:
        docker("rm", "-fv", cid)


if __name__ == "__main__":
    main()
    restart_policy()
