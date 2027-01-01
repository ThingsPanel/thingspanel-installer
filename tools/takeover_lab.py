"""Independent fixture operator, never included in the upgrade archive."""

import sys, os, subprocess as sp, secrets, json, socket, re
from pathlib import Path
from build_trial import TAG, OLD, iso
from port_bridge import PORTS
from isolated import docker, require, compose

ROOT = Path(__file__).resolve().parents[1]


def create(path, project):
    require(
        re.fullmatch("[a-z][a-z0-9_-]{3,35}", project)
        and not path.exists()
        and path.resolve() == path,
        "new private directory required",
    )
    require(
        not os.getenv("DOCKER_HOST")
        and docker(
            "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
        ).startswith("unix:///"),
        "local engine only",
    )
    for what in ("container", "network", "volume"):
        require(
            not docker(
                what,
                "ls",
                "-aq" if what == "container" else "-q",
                "--filter",
                "name=" + project,
            ),
            "project in use",
        )
    iso.PINS.update(
        {
            "registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-"
            + k
            + ":v1.4.9": "sha256:" + v
            for k, v in OLD.items()
        }
    )
    images = iso.images()
    path.mkdir(mode=0o700)
    for name in ["VERSION", *iso.FILES]:
        dst = path / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(sp.check_output(["git", "-C", ROOT, "show", TAG + ":" + name]))
    iso.isolate(path, project)
    ports = {}
    held = []
    for k in PORTS:
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        ports[k] = s.getsockname()[1]
        held.append(s)
    override = ["services:"]
    for k in sorted(set(PORTS.values())):
        override.extend(["  " + k + ":", "    ports: !reset []"])
    doc = iso.yaml.safe_load((path / "docker-compose.yml").read_bytes())
    volumes = [
        v
        for v in doc["services"]["notification-manager"]["volumes"]
        if "docker.sock" not in v
    ]
    override.extend(
        [
            "  notification-manager:",
            "    volumes: !override " + json.dumps(volumes),
            "  notification-gateway:",
            "    image: public.ecr.aws/docker/library/alpine:3.21",
            "networks:",
            "  thingspanel_network:",
            "    internal: true",
        ]
    )
    (path / "docker-compose.override.yml").write_text("\n".join(override) + "\n")
    (path / ".env").write_text(
        "TP_DATABASE_PASSWORD="
        + secrets.token_hex(24)
        + "\nCOMPOSE_PROJECT_NAME="
        + project
        + "\nTP_THINGSVIS_SERVER_CONTAINER="
        + project
        + "-server\nTP_THINGSVIS_STUDIO_CONTAINER="
        + project
        + "-studio\n"
    )
    sys.path.insert(0, str(path / "config/native"))
    import prepare

    raw = prepare.command

    def safe(*args, data=None):
        if args[:2] in [("docker", "run"), ("docker", "create")]:
            args = (*args[:2], "--pull", "never", "--network", "none", *args[2:])
        return raw(*args, data=data)

    prepare.command = safe
    prepare.check_thingsvis_database(True)
    env = prepare.configure()
    prepare.check_thingsvis_database()
    config = json.loads(compose("config", "--format", "json"))
    require(
        config["networks"]["thingspanel_network"]["internal"]
        and len(config["services"]) == 20,
        "unsafe legacy config",
    )
    for svc in config["services"].values():
        require(
            not svc.get("ports")
            and not svc.get("privileged")
            and svc["image"] in images
            and all(
                v["type"] == "volume"
                or v.get("read_only")
                and path in Path(v["source"]).resolve().parents
                for v in svc.get("volumes", [])
            ),
            "unsafe mount or port",
        )
    prepare.bootstrap()
    prepare.refresh(env)
    prepare.update_files().upgrade_service_voucher_148(path)
    compose("up", "-d", "--pull", "never", "--wait", "--wait-timeout", "240")
    net = project + "_thingspanel_network"
    edge = project + "_local"
    docker(
        "network",
        "create",
        "--opt",
        "com.docker.network.bridge.enable_ip_masquerade=false",
        edge,
    )
    for sock in held:
        sock.close()
    publish = [a for k, v in ports.items() for a in ("-p", f"127.0.0.1:{v}:{k}")]
    cid = docker(
        "run",
        "-d",
        "--name",
        project + "-entry",
        "--network",
        edge,
        "--network",
        net,
        "--pull",
        "never",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--restart",
        "unless-stopped",
        *publish,
        images["python:3.12-alpine"][0],
        "python3",
        "-IB",
        "-c",
        (ROOT / "tools/port_bridge.py").read_text(),
    )
    print(
        "old web", "http://127.0.0.1:" + str(ports[8080]), "entry", cid[:12], flush=True
    )


if __name__ == "__main__":
    os.umask(0o077)
    create(Path(sys.argv[1]).absolute(), sys.argv[2])
