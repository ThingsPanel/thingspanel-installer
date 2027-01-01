"""Offline Linux Docker handoff. This archive contains no lab credentials or setup tool."""

import concurrent.futures as futures, fcntl, http.client, json, os, re, secrets, shutil, signal, socket, subprocess as sp, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "config/native"), str(ROOT / "tools")]
import isolated as iso, catchup as c
from isolated import docker, require, digest
from pg_local import BACKUP, FENCE, UNFENCE
from port_bridge import PORTS

PACK = json.loads((ROOT / "images.json").read_bytes())
PREFIX = "com.docker.compose."
BRIDGE = (ROOT / "tools/port_bridge.py").read_text()
PYTHON = PACK["ids"]["python:3.12-alpine"][0]


def report(phase, **info):
    print(json.dumps(dict(stage=phase, **info), ensure_ascii=False), flush=True)


def verify_media():
    require(
        not sys.flags.optimize and sys.version_info >= (3, 10), "Python 3.10+ required"
    )
    for row in (ROOT / "SHA256SUMS").read_text().splitlines():
        pin, name = row.split("  ", 1)
        require(
            (ROOT / name).resolve() == ROOT / name and digest(ROOT / name) == pin,
            "media mismatch",
        )
    require(
        docker(
            "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
        ).startswith("unix:///")
        and not os.getenv("DOCKER_HOST"),
        "local Docker only",
    )
    old = iso.PINS.copy()
    try:
        iso.PINS.update(PACK["pins"])
        require(iso.images() == PACK["ids"], "media architecture or digest mismatch")
    finally:
        iso.PINS.clear()
        iso.PINS.update(old)


def inspect(*ids):
    require(
        ids and all(re.fullmatch("[0-9a-f]{12,64}", x) for x in ids), "bad object ID"
    )
    return json.loads(docker("inspect", *ids))


def labels(row):
    return row["Config"]["Labels"]


def config_digest(path):
    return {
        n: digest(path / n)
        for n in (
            "docker-compose.yml",
            "docker-compose.override.yml",
            ".env",
            "VERSION",
            "niginx.conf",
        )
        if (path / n).exists()
    }


def installation(path, version, project=None):
    require(
        path.resolve() == path
        and path.is_dir()
        and path.stat().st_uid == os.getuid()
        and not path.stat().st_mode & 0o022,
        "invalid install directory",
    )
    if not project:
        ids = docker(
            "ps",
            "-aq",
            "--filter",
            "label=" + PREFIX + "project.working_dir=" + str(path),
            "--filter",
            "label=" + PREFIX + "service=postgres",
        ).splitlines()
        require(len(ids) == 1, "请选择唯一的本机 Compose 目录")
        project = labels(inspect(*ids)[0])[PREFIX + "project"]
    require(re.fullmatch("[a-z0-9][a-z0-9_-]{0,58}", project), "invalid project")
    ids = docker(
        "ps", "-aq", "--filter", "label=" + PREFIX + "project=" + project
    ).splitlines()
    require(len(ids) == 20, "unsupported project topology")
    services = {}
    ports = {}
    policy = {}
    net = project + "_thingspanel_network"
    layout = json.loads(docker("network", "inspect", net))[0]
    require(
        layout["Labels"].get(PREFIX + "project") == project
        and layout["Driver"] == "bridge",
        "unknown network owner",
    )
    doc = iso.yaml.safe_load((ROOT / "docker-compose.yml").read_bytes())["services"]
    for row in inspect(*ids):
        lab = labels(row)
        name = lab[PREFIX + "service"]
        host = row["HostConfig"]
        require(
            str(path / "docker-compose.yml")
            in lab[PREFIX + "project.config_files"].split(",")
            and lab[PREFIX + "project"] == project
            and lab[PREFIX + "project.working_dir"] == str(path)
            and name in doc
            and name != "tdengine"
            and name not in services,
            "foreign service",
        )
        tag = doc[name]["image"].split(":-")[-1].rstrip("}").replace("v1.4.11", version)
        if tag == "alpine:3.21":
            tag = "public.ecr.aws/docker/library/alpine:3.21"
        require(
            row["Image"] == PACK["ids"][tag][0]
            and not host["Privileged"]
            and not host["ExtraHosts"],
            "unknown image or privileges " + name,
        )
        require(
            all(
                (
                    name == "notification-manager"
                    and version == "v1.4.9"
                    and m["Type"] == "bind"
                    and m["Source"] == m["Destination"] == "/var/run/docker.sock"
                )
                or (m["Type"] == "volume" and m["Name"].startswith(project + "_"))
                or (
                    m["Type"] == "bind"
                    and not m["RW"]
                    and path in Path(m["Source"]).resolve().parents
                )
                for m in row["Mounts"]
            ),
            "unapproved mount",
        )
        require(
            (
                set(row["NetworkSettings"]["Networks"]) == {net}
                or (
                    name == "mosquitto" and host["NetworkMode"].startswith("container:")
                )
                or (not row["State"]["Running"] and host["NetworkMode"] == net)
                or (
                    version == "v1.4.9"
                    and name == "redis"
                    and not row["NetworkSettings"]["Networks"]
                    and host["NetworkMode"] == net
                )
            )
            and host["RestartPolicy"]["Name"] in ("no", "unless-stopped"),
            "network/policy mismatch " + name,
        )
        services[name] = row["Id"]
        policy[name] = host["RestartPolicy"]["Name"]
        for k, v in (host.get("PortBindings") or {}).items():
            require(
                k not in ports
                and k.endswith("/tcp")
                and PORTS.get(int(k[:-4])) == name,
                "unexpected public port",
            )
            ports[k] = v
    return project, services, ports, policy, layout


def bindings(ports):
    require(
        set(ports) == {str(k) + "/tcp" for k in PORTS}, "need all nine original ports"
    )
    result = {}
    for k, v in ports.items():
        require(
            len(v) == 1
            and v[0]["HostIp"] in ("127.0.0.1", "0.0.0.0", "")
            and 0 < int(v[0]["HostPort"]) < 65536,
            "unsupported interface or protocol",
        )
        result[k[:-4]] = int(v[0]["HostPort"])
    require(len(set(result.values())) == 9, "port collision")
    return result


def bridge(cid, net, ports):
    row = inspect(cid)[0]
    require(
        row["Image"] == PYTHON
        and row["Config"]["Cmd"] == ["python3", "-IB", "-c", BRIDGE]
        and not row["Mounts"]
        and not row["HostConfig"]["Privileged"]
        and row["HostConfig"]["ReadonlyRootfs"]
        and row["HostConfig"]["CapDrop"] == ["ALL"]
        and bindings(row["HostConfig"]["PortBindings"]) == ports,
        "unknown gateway",
    )
    if row["State"]["Running"]:
        require(net in row["NetworkSettings"]["Networks"], "gateway disconnected")
    return row


def running(ids):
    require(
        all(
            r["State"]["Running"] and not r["State"]["Paused"]
            for r in inspect(*ids.values())
        ),
        "service stopped",
    )


GUARD = b"# Upgraded. Do not restart the retired stack. Use upgrade --status DIR or upgrade --recover DIR.\nservices: false\n"


def retire(path, s):
    original = path / "docker-compose.yml"
    if original.read_bytes() == GUARD:
        return
    require(
        digest(original) == s["config"]["docker-compose.yml"],
        "source changed before handoff",
    )
    for filename, content in [
        ("original.yml", original.read_bytes()),
        ("locked.yml", GUARD),
    ]:
        with (WORK / filename).open("wb") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
    os.replace(WORK / "locked.yml", original)
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def identify(path):
    require(
        not any(
            (path / n).exists()
            for n in ("compose.yml", "compose.yaml", "docker-compose.yaml")
        ),
        "ambiguous Compose entry",
    )
    require(
        not re.search(r"(?m)^COMPOSE_FILE=", (path / ".env").read_text()),
        "custom Compose entry",
    )

    require(
        (path / "VERSION").read_text().strip() == "v1.4.9"
        and all(
            digest(path / n) == digest(ROOT / "legacy" / n)
            for n in (
                "docker-compose.yml",
                "niginx.conf",
                "config/native/prepare.py",
                "config/native/update.py",
            )
        ),
        "only frozen v1.4.9",
    )
    project, services, ports, policy, layout = installation(path, "v1.4.9")
    running(services)
    ingress = None
    if not ports:
        require(layout["Internal"], "external network not supported")
        other = set(layout["Containers"]) - set(services.values())
        require(len(other) == 1, "missing unique port owner")
        ingress = other.pop()
        ports = inspect(ingress)[0]["HostConfig"]["PortBindings"]
        bridge(ingress, layout["Name"], bindings(ports))
    else:
        require(
            not set(layout["Containers"]) - set(services.values()),
            "unexpected network peer",
        )
    pg = services["postgres"]
    require(
        c.db(
            pg, "SELECT count(*) FROM users WHERE authority='SYS_ADMIN' AND status='N'"
        )
        == "1",
        "requires unique active administrator",
    )
    require(c.db(pg, "SHOW server_version_num").startswith("14"), "PG14 required")
    c.check_scope(pg)
    require(not c.watched(pg), "existing transfer in progress")
    c.valid_tenants(pg)
    return dict(
        source=str(path),
        project=project,
        old=services,
        policy=policy,
        ports=bindings(ports),
        addresses={k[:-4]: v[0]["HostIp"] for k, v in ports.items()},
        entry=ingress,
        config=config_digest(path),
        target="transfer" + secrets.token_hex(7),
        release=digest(ROOT / "SHA256SUMS"),
    )


def own(s, path, target=False):
    config = config_digest(path)
    if (path / "docker-compose.yml").read_bytes() == GUARD:
        require((WORK / "grant").exists(), "missing grant")
        config["docker-compose.yml"] = digest(WORK / "original.yml")
    require(
        s["source"] == str(path)
        and s["release"] == digest(ROOT / "SHA256SUMS")
        and s["config"] == config,
        "project or package drift",
    )
    name, ids, ports, _, layout = installation(path, "v1.4.9", s["project"])
    require(ids == s["old"], "original containers changed")
    if s["entry"]:
        require(not ports, "duplicate entry")
        ports = bridge(s["entry"], layout["Name"], s["ports"])["HostConfig"][
            "PortBindings"
        ]
    require(
        bindings(ports) == s["ports"]
        and {k[:-4]: v[0]["HostIp"] for k, v in ports.items()} == s["addresses"],
        "source ports changed",
    )
    if target:
        require(
            re.fullmatch("transfer[0-9a-f]{14}", s["target"])
            and installation(WORK / "target", "v1.4.11", s["target"])[1] == s["new"],
            "target changed",
        )
        require(
            config_digest(WORK / "target") == s["target_files"],
            "changed target configuration",
        )
        for n, pin in iso.FILES.items():
            require(
                (WORK / "target" / n).resolve() == WORK / "target" / n
                and digest(WORK / "target" / n)
                == (s["target_files"][n] if n == "docker-compose.yml" else pin),
                "changed installer mount",
            )
        live_gateway(s)


def save(s, phase):
    s["phase"] = phase
    iso.save(WORK, s)
    report(phase)


def backup(s):
    pg = s["old"]["postgres"]
    require(shutil.disk_usage(WORK).free > 2**30, "low disk space")
    if not c.watched(pg):
        c.db(pg, c.TRACK)
    require(c.watched(pg), "watch unavailable")
    s["baseline"] = c.baseline(pg)
    with (WORK / "pending.tar").open("wb") as f:
        p = sp.run(
            [
                "docker",
                "exec",
                "-u",
                "postgres",
                "-i",
                pg,
                "sh",
                "-ec",
                BACKUP.replace("@SNAP@", c.baseline_script()),
            ],
            input=("\n".join(s["baseline"]) + "\n").encode(),
            stdout=f,
            stderr=sp.PIPE,
        )
        require(not p.returncode, "备份验证失败或未支持的对象有写入，原服务保留")
        os.fsync(f.fileno())
    os.replace(WORK / "pending.tar", WORK / "pg.tar")
    s["backup"] = digest(WORK / "pg.tar")
    save(s, "backed_up")


def make_target(s):
    target = WORK / "target"
    target.mkdir()
    for n, pin in iso.FILES.items():
        require(digest(ROOT / n) == pin, "installer drift")
        (target / n).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / n, target / n)
        if n.endswith(".sh"):
            (target / n).chmod(0o700)
    env = dict(
        row.split("=", 1)
        for row in (Path(s["source"]) / ".env").read_text().splitlines()
        if "=" in row and not row.startswith("#")
    )
    require(
        not env.get("TP_THINGSVIS_AUTH_POLICY")
        and not env.get("TP_THINGSVIS_AUTH_POLICY_TARGET"),
        "unsupported auth policy",
    )
    keys = [
        "TP_DATABASE_PASSWORD",
        "TP_NATIVE_DB_PASSWORD",
        "TP_NOTIFICATION_KEYRING_B64",
        "METADATA_CREDENTIAL_KEYRING_B64",
        "TP_NOTIFICATION_SMTP_ADAPTER_TOKEN",
        "TP_NOTIFICATION_UNIPUSH_ADAPTER_TOKEN",
        "TP_NOTIFICATION_WEBHOOK_ADAPTER_TOKEN",
    ]
    require(
        all(re.fullmatch("[A-Za-z0-9+=/_-]{8,1024}", env[k]) for k in keys),
        "unsupported key format",
    )
    (target / ".env").write_text("".join(k + "=" + env[k] + "\n" for k in keys))
    iso.isolate(target, s["target"])
    idx = iso.images()
    iso.topology(idx)
    require(digest(WORK / "pg.tar") == s["backup"], "backup mismatch")
    iso.clone(WORK, idx, s["target"])
    p = iso.prepare()
    db = iso.Sql()
    try:
        db(c.HOST, c.UNTRACK)
        iso.release_sql(p, db)
    finally:
        db.close()
    iso.compose("up", "--no-start", "--no-deps", "--pull", "never", "backend")
    preserve_identity(s)
    iso.compose("up", "-d", "--pull", "never", "--wait", "--wait-timeout", "240")
    s["new"] = installation(target, "v1.4.11", s["target"])[1]
    s["target_files"] = config_digest(target)
    save(s, "restored")


def volume(project, key):
    v = project + "_" + key
    labels = json.loads(docker("volume", "inspect", v))[0]["Labels"]
    require(
        labels[PREFIX + "project"] == project and labels[PREFIX + "volume"] == key,
        "volume ownership mismatch",
    )
    return v


def preserve_identity(s):
    old = volume(s["project"], "go_configs")
    new = volume(s["target"], "go_configs")
    docker(
        "run",
        "--rm",
        "--network",
        "none",
        "--pull",
        "never",
        "--read-only",
        "-v",
        old + ":/old:ro",
        "-v",
        new + ":/new",
        PYTHON,
        "sh",
        "-ec",
        """test -f /old/.instance_id && test ! -L /old/.instance_id && test ! -e /new/.instance_id
cp -p /old/.instance_id /new/.instance_id
cmp /old/.instance_id /new/.instance_id""",
    )


def protected_files(s):
    # No stale volume is mounted into the target. Refuse custom files until they have their own transfer.
    volumes = docker(
        "volume", "ls", "-q", "--filter", "label=" + PREFIX + "project=" + s["project"]
    ).splitlines()
    require(
        len(volumes) == 15 and all(n.startswith(s["project"] + "_") for n in volumes),
        "unknown volume set",
    )
    opts = [
        arg
        for v in volumes
        if not v.endswith("_postgres_data")
        for arg in [
            "--mount",
            "type=volume,source="
            + v
            + ",destination=/input/"
            + v[len(s["project"]) + 1 :]
            + ",readonly",
        ]
    ]
    image = next(
        v[0] for k, v in PACK["ids"].items() if k.endswith("/thingspanel-go:v1.4.9")
    )
    data = docker(
        "run",
        "--rm",
        "--pull",
        "never",
        "--network",
        "none",
        "--read-only",
        *opts,
        "--entrypoint",
        "sh",
        image,
        "-ec",
        """set -eu
for key in configs files;do
  dir=/input/go_$key
  test -z "$(find "$dir" -type l)"
  signature() { (cd "$1"; find . -type f ! -path './.instance_id' -exec sha256sum {} \\; |sort|sha256sum); }
  test "$(signature /go/src/app/$key)" = "$(signature "$dir")"
done
for dir in /input/*; do
 case "$dir" in
 */go_files|*/go_configs|*/notification_generic_state|*/notification_generic_runtime) ;;
 */redis_data) test -z "$(find "$dir" -type f ! -name dump.rdb)" ;;
 *) test -z "$(find "$dir" -type f -o -type l)" ;;
 esac
done
find /input -type f ! -path /input/redis_data/dump.rdb -exec sha256sum {} \\; |sort|sha256sum""",
    )
    require(re.fullmatch("[a-f0-9]{64}  -", data), "unknown state")
    return data


def sessions(cid, archive=False):
    args = inspect(cid)[0]["Config"]["Cmd"]
    secret = args[args.index("--requirepass") + 1]
    script = """set -eu
read -r REDISCLI_AUTH
export REDISCLI_AUTH
test "$(redis-cli --raw PING)" = PONG
test -z "$(redis-cli --raw INFO keyspace|grep '^db'|grep -v '^db1:' || true)"
redis-cli --raw -n 1 EVAL '
if redis.call("DBSIZE")>5000 then return -1 end
local pos="0"
repeat
 local rows=redis.call("SCAN",pos,"COUNT",200)
 pos=rows[1]
 for _,k in ipairs(rows[2]) do
  if not string.match(k,"^eyJ[%w_-]+%.[%w_-]+%.[%w_-]+$") or redis.call("TTL",k)<0 or redis.call("GET",k)~="1" then return -1 end
 end
until pos=="0"
return redis.call("DBSIZE")' 0
"""
    command = ["docker", "exec", "-i", cid, "sh", "-ec"]
    auth = (secret + "\n").encode()
    if archive:
        script += """test "$(redis-cli --raw SAVE)" = OK
redis-check-rdb /data/dump.rdb >/dev/null
test "$(wc -c < /data/dump.rdb)" -le 67108864
sha256sum /data/dump.rdb
cat /data/dump.rdb
"""
        path = WORK / ("sessions-" + secrets.token_hex(4) + ".rdb")
        with sp.Popen(
            [*command, script], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL
        ) as proc:
            proc.stdin.write(auth)
            proc.stdin.close()
            count = proc.stdout.readline(64).strip()
            checksum = proc.stdout.readline(128).split()
            with path.open("xb") as out:
                shutil.copyfileobj(proc.stdout, out)
                out.flush()
                os.fsync(out.fileno())
            require(
                proc.wait() == 0
                and count.isdigit()
                and checksum
                and checksum[0] == digest(path).encode(),
                "Redis archive or keyspace mismatch",
            )
        report("sessions_archived", expired_at_upgrade=int(count), sha256=digest(path))
    else:
        count = docker(*command[1:], script, data=auth)
        require(count.isdigit(), "non-session Redis data or queue detected")
    return int(count)


def endpoint(ports):
    conn = http.client.HTTPConnection("127.0.0.1", ports["8080"], timeout=1.5)
    try:
        conn.request("GET", "/api/v1/sys_version")
        r = conn.getresponse()
        if r.status != 200 or not json.loads(r.read()):
            return False
        for port in ports.values():
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                pass
        return True
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def prepare_port(s):
    target = s["target"]
    edge = target + "_inbound"
    require(
        not docker("network", "ls", "-q", "--filter", "name=^" + edge + "$"),
        "network exists",
    )
    docker(
        "network",
        "create",
        "--label",
        "io.thingspanel.transfer=" + target,
        "--opt",
        "com.docker.network.bridge.enable_ip_masquerade=false",
        edge,
    )
    ports = []
    for k, v in s["ports"].items():
        ip = s["addresses"][k]
        ports += ["-p", (ip + ":" if ip else "") + str(v) + ":" + k]
    cid = docker(
        "create",
        "--name",
        target + "-ports",
        "--label",
        "io.thingspanel.transfer=" + target,
        "--network",
        edge,
        "--network",
        target + "_thingspanel_network",
        "--pull",
        "never",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--restart",
        "no",
        *ports,
        PYTHON,
        "python3",
        "-IB",
        "-c",
        BRIDGE,
    )
    s["next"] = cid
    bridge(cid, target + "_thingspanel_network", s["ports"])
    save(s, "prepared")


def fence(pg):
    code = (
        """set -eu
("""
        + FENCE
        + """)
psql -U postgres -d postgres -XqAt -v ON_ERROR_STOP=1 -c "SELECT pg_terminate_backend(pid,1500) FROM pg_stat_activity WHERE client_addr IS NOT NULL" >/dev/null
psql -U postgres -d postgres -XqAt -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM pg_hba_file_rules WHERE line_number IN (1,2) AND auth_method='reject' AND error IS NULL UNION ALL SELECT count(*) FROM pg_stat_activity WHERE client_addr IS NOT NULL"
"""
    )
    require(
        docker("exec", "-u", "postgres", pg, "sh", "-ec", code) == "2\n0",
        "old client still connected",
    )


def denied(pg):
    require(
        c.db(
            pg,
            "SELECT count(*) FROM pg_hba_file_rules WHERE line_number IN (1,2) AND auth_method='reject' AND error IS NULL UNION ALL SELECT count(*) FROM pg_stat_activity WHERE client_addr IS NOT NULL",
            "postgres",
        )
        == "2\n0",
        "old fence lost",
    )


def policies(s, enable):
    groups = {}
    for svc, cid in s["old"].items():
        groups.setdefault(s["policy"][svc] if enable else "no", []).append(cid)
    if s["entry"]:
        groups.setdefault("unless-stopped" if enable else "no", []).append(s["entry"])
    for policy, ids in groups.items():
        require(policy in ("unless-stopped", "no"), "invalid policy")
        docker("update", "--restart=" + policy, *ids)


def reopen(path, s):
    own(s, path, True)
    require(
        not (WORK / "grant").exists() and not inspect(s["next"])[0]["State"]["Running"],
        "cannot resume previous writer",
    )
    old = s["old"]
    state = {r["Id"]: r["State"] for r in inspect(*old.values())}
    if not state[old["postgres"]]["Running"]:
        docker("start", old["postgres"])
        for _ in range(100):
            if (
                sp.run(
                    ["docker", "exec", old["postgres"], "pg_isready", "-U", "postgres"],
                    capture_output=True,
                ).returncode
                == 0
            ):
                break
            time.sleep(0.2)
    docker("exec", "-u", "postgres", old["postgres"], "sh", "-ec", UNFENCE)
    paused = [k for k, v in state.items() if v["Paused"]]
    if paused:
        docker("unpause", *paused)
    if not s["entry"] and not inspect(old["redis"])[0]["NetworkSettings"]["Networks"]:
        docker(
            "network",
            "connect",
            "--alias",
            "redis",
            s["project"] + "_thingspanel_network",
            old["redis"],
        )
    stopped = [k for k, v in state.items() if not v["Running"] and k != old["postgres"]]
    if stopped:
        docker("start", *stopped)
    if s["entry"] and not inspect(s["entry"])[0]["State"]["Running"]:
        docker("start", s["entry"])
    policies(s, True)
    for _ in range(60):
        if endpoint(s["ports"]):
            break
        time.sleep(0.25)
    else:
        raise RuntimeError("old endpoint recovery incomplete")
    save(s, "prepared")


def catchup(s, fields, owners, i):
    old, new = (s[k]["postgres"] for k in ("old", "new"))
    result = c.sync(old, new, fields, owners)
    report("sync", iteration=i, **result)


def compare(s, pg):
    require(c.baseline(pg) == s["baseline"], "未支持对象、结构或序列发生变化，拒绝接管")


def check_files(s):
    require(protected_files(s) == s["files"], "文件或消息状态已变更，拒绝接管")


def verify_history(left, right):
    require(left == right, "history changed")
    report(
        "history",
        count=left[0],
        sha256=left[1],
        algorithm="pg14-record-sha256-copy-binary-sha256",
    )


def clock(start):
    ms = (time.monotonic() - start) * 1000
    if not 0 <= ms < 30000:
        raise TimeoutError("pause exceeded")
    return ms


def timeout(*args):
    raise TimeoutError("pause exceeded")


def pause_writers(s, closed):
    old = s["old"]
    docker("pause", *(v for k, v in old.items() if k not in ("postgres", "redis")))
    if closed:
        closed.result()
    else:
        # Stop all remote Redis writers before the last authenticated local snapshot.
        docker(
            "network", "disconnect", s["project"] + "_thingspanel_network", old["redis"]
        )
        require(
            not inspect(old["redis"])[0]["NetworkSettings"]["Networks"],
            "Redis still exposed",
        )
    sessions(old["redis"], True)
    docker("pause", old["redis"])


def release_direct_ports(s):
    # The original host process is never replaced unless every published port belongs to it.
    pub = [s["old"][k] for k in set(PORTS.values()) if k != "postgres"]
    docker("kill", *pub)
    docker("stop", "-t", "5", s["old"]["postgres"])


def live_gateway(s):
    info = bridge(s["next"], s["target"] + "_thingspanel_network", s["ports"])
    require(
        labels(info).get("io.thingspanel.transfer") == s["target"]
        and all(
            v[0]["HostIp"] == s["addresses"][k[:-4]]
            for k, v in info["HostConfig"]["PortBindings"].items()
        ),
        "gateway ownership or exposure changed",
    )
    return info["State"]["Running"]


def transfer(path, s):
    own(s, path, True)
    require(not live_gateway(s), "new port active before grant")
    old, new = s["old"]["postgres"], s["new"]["postgres"]
    running(s["old"])
    running(s["new"])
    require(c.watched(old) and not c.watched(new), "tracking state invalid")
    fields = c.catalog(old)
    owners = c.valid_tenants(old)
    mounts = []
    for side in ["project", "target"]:
        for key in [
            "go_configs",
            "go_files",
            "notification_generic_state",
            "notification_generic_runtime",
        ]:
            mounts.extend(
                ["-v", volume(s[side], key) + ":/" + side + "/" + key + ":ro"]
            )
    docker(
        "run",
        "--rm",
        "--pull",
        "never",
        "--network",
        "none",
        "--read-only",
        *mounts,
        PYTHON,
        "sh",
        "-ec",
        "cmp /project/go_configs/.instance_id /target/go_configs/.instance_id; for v in go_files notification_generic_state notification_generic_runtime; do diff -qr /project/$v /target/$v; done",
    )
    check_files(s)
    sessions(s["old"]["redis"])
    compare(s, old)
    for i in range(3):
        catchup(s, fields, owners, i + 1)
        if i == 0:
            docker("restart", "-t", "25", s["new"]["backend"])
        if i < 2:
            time.sleep(0.35)
    for _ in range(60):
        info = inspect(s["new"]["backend"])[0]["State"]
        if info["Running"] and info.get("Health", {}).get("Status") == "healthy":
            break
        time.sleep(0.3)
    else:
        raise RuntimeError("target backend restart failed")
    compare(s, old)
    running(s["new"])
    own(s, path, True)
    require(endpoint(s["ports"]), "old URL not responding")
    save(s, "arming")
    policies(s, False)
    previous = signal.signal(signal.SIGALRM, timeout)
    started = time.monotonic()
    signal.setitimer(signal.ITIMER_REAL, 30)
    try:
        save(s, "fencing")
        with futures.ThreadPoolExecutor(6) as pool:
            closed = pool.submit(docker, "kill", s["entry"]) if s["entry"] else None
            stopped = pool.submit(pause_writers, s, closed)
            # From this barrier all old TCP clients are rejected and terminated.
            # Check the source while the other services and Redis finish sealing.
            fence(old)
            report("database_sealed", ms=round(clock(started), 2))
            source = pool.submit(c.history, old)
            same = pool.submit(compare, s, old)

            def seal_files():
                stopped.result()
                report("sealed", ms=round(clock(started), 2))
                check_files(s)

            files = pool.submit(seal_files)
            catchup(s, fields, owners, "final")
            target = pool.submit(c.history, new)
            same.result()
            files.result()
            verify_history(source.result(), target.result())
            denied(old)
        report("reconciled", ms=round(clock(started), 2))
        if not s["entry"]:
            release_direct_ports(s)
        clock(started)
        with (WORK / "grant").open("x") as f:
            f.write(s["next"])
            f.flush()
            os.fsync(f.fileno())
        retire(path, s)
        save(s, "publishing")
        clock(started)
        docker("start", s["next"])
        for _ in range(60):
            if endpoint(s["ports"]):
                break
            time.sleep(0.05)
        else:
            raise RuntimeError("new URL unavailable")
        s["pause_ms"] = round(clock(started), 3)
        save(s, "active")
        clock(started)
    except BaseException as exc:
        signal.setitimer(signal.ITIMER_REAL, 0)
        if (WORK / "grant").exists() or isinstance(exc, TimeoutError):
            save(s, "frozen")
            if live_gateway(s):
                docker("kill", s["next"])
        else:
            reopen(path, s)
        raise
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    report(
        "handoff",
        pause_ms=s["pause_ms"],
        target_met=s["pause_ms"] <= 5000,
        web=s["ports"]["8080"],
    )


def retired(s):
    old = inspect(*s["old"].values())
    for row in old:
        require(
            row["HostConfig"]["RestartPolicy"]["Name"] == "no",
            "retired restart policy changed",
        )
        if row["Id"] != s["old"]["postgres"]:
            require(
                row["State"]["Paused"] or not row["State"]["Running"],
                "retired service is active",
            )
    if inspect(s["old"]["postgres"])[0]["State"]["Running"]:
        denied(s["old"]["postgres"])
    if s["entry"]:
        require(not inspect(s["entry"])[0]["State"]["Running"], "legacy route revived")


def manage(path, s, mode):
    require(
        s["phase"] == "active"
        and (WORK / "grant").read_text() == s["next"]
        and (path / "docker-compose.yml").read_bytes() == GUARD,
        "no confirmed active installation",
    )
    own(s, path, True)
    retired(s)
    if mode == "--status":
        running(s["new"])
        require(
            live_gateway(s) and endpoint(s["ports"]), "target not ready; use --recover"
        )
        report(
            "active",
            directory=str(WORK / "target"),
            web=s["ports"]["8080"],
            ports=s["ports"],
            version="v1.4.11",
        )
        return
    if mode == "--restart":
        if live_gateway(s):
            docker("stop", "-t", "2", s["next"])
        docker("stop", "-t", "20", *s["new"].values())
    if mode in ("--restart", "--recover"):
        iso.isolate(WORK / "target", s["target"])
        # Preserve all container IDs, mounted volumes and the committed target.
        iso.compose(
            "up",
            "-d",
            "--no-recreate",
            "--pull",
            "never",
            "--wait",
            "--wait-timeout",
            "180",
        )
        own(s, path, True)
    check_active(path, s)


def check_active(path, s):
    own(s, path, True)
    require((WORK / "grant").read_text() == s["next"], "missing grant")
    retired(s)
    require(
        (path / "docker-compose.yml").read_bytes() == GUARD, "retirement marker lost"
    )
    running(s["new"])
    if not live_gateway(s):
        docker("start", s["next"])
    for _ in range(40):
        if endpoint(s["ports"]):
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("new endpoint verification failed")
    ids = [*s["new"].values(), s["next"]]
    if not all(
        r["HostConfig"]["RestartPolicy"]["Name"] == "unless-stopped"
        for r in inspect(*ids)
    ):
        docker("update", "--restart=unless-stopped", *ids)
    report(
        "verified",
        directory=str(WORK / "target"),
        web=s["ports"]["8080"],
        ports=9,
        history=c.history(s["new"]["postgres"]),
        delivery=False,
    )
    require(s["pause_ms"] <= 5000, "已切换，停写超过 5 秒目标，保留结果供复核")


def main(args):
    global WORK
    os.umask(0o077)
    mode = args.pop(0) if args and args[0].startswith("--") else ""
    require(
        mode in ("", "--recover", "--restart", "--status") and len(args) == 1,
        "upgrade [--status|--recover|--restart] INSTALL_DIRECTORY",
    )
    verify_media()
    path = Path(args[0]).absolute()
    require(path.resolve() == path, "linked path")
    WORK = path / ".upgrade-1411"
    if not WORK.exists():
        require(not mode, "no upgrade found")
        s = identify(path)
        require(endpoint(s["ports"]), "原网页或端口未就绪")
        s["files"] = protected_files(s)
        count = sessions(s["old"]["redis"])
        report(
            "plan",
            project=s["project"],
            ports=s["ports"],
            addresses=s["addresses"],
            sessions_to_expire=count,
        )
        if (
            input("确认备份、跟踪遥测并将以上端口移交 v1.4.11？输入 YES 继续 ").strip()
            != "YES"
        ):
            return
        WORK.mkdir(mode=0o700)
        save(s, "confirmed")
    require(
        WORK.resolve() == WORK
        and WORK.stat().st_uid == os.getuid()
        and not WORK.stat().st_mode & 0o077,
        "private workspace required",
    )
    with (WORK / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        s = json.loads((WORK / "state.json").read_bytes())
        own(s, path)
        if s["phase"] == "active":
            return manage(path, s, mode)
        require(mode in ("", "--recover"), "upgrade not complete")
        require(not (WORK / "grant").exists(), "已有授权记录，禁止回写旧版")
        if s["phase"] == "confirmed":
            backup(s)
        if s["phase"] == "backed_up":
            save(s, "restoring")
            make_target(s)
        if s["phase"] == "restored":
            prepare_port(s)
        if s["phase"] in ("arming", "fencing"):
            reopen(path, s)
        require(s["phase"] == "prepared", "无法证明安全重放，保留现场")
        transfer(path, s)
        check_active(path, s)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except BaseException as exc:
        print(
            "保留现场",
            type(exc).__name__,
            str(exc) if isinstance(exc, RuntimeError) else "",
            file=sys.stderr,
        )
        raise SystemExit(1)
