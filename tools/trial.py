"""Private Linux Docker trial. The only supported source is an isolated local installation."""

import fcntl
import json
import os
import re
import secrets
import signal
import shutil
import socket
import subprocess as sp
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "config/native")]
import isolated as iso
from isolated import digest, docker, require

HOME = ROOT / "instance"
OLD = HOME / "v149"
JOB = HOME / "upgrade"
COPY = HOME / "backup"
MEDIA = json.loads((ROOT / "images.json").read_bytes())
PIN = MEDIA["pins"]
IDS = MEDIA["ids"]
PREFIX = "com.docker.compose."


def check():
    require(
        sys.flags.optimize == 0 and sys.version_info >= (3, 10), "Python 3.10+ required"
    )
    for row in (ROOT / "SHA256SUMS").read_text().splitlines():
        h, n = row.split("  ", 1)
        p = ROOT / n
        require(p.resolve() == p and digest(p) == h, "installation files changed")
    require(
        docker(
            "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
        ).startswith("unix:///")
        and not os.environ.get("DOCKER_HOST"),
        "local Docker only",
    )
    iso.PINS.update(PIN)
    require(iso.images() == IDS, "local image mismatch")


def store(s, phase):
    s["phase"] = phase
    iso.save(HOME, s)
    print(phase, flush=True)


def read(p):
    return json.loads((p / "state.json").read_bytes())


def lock(name):
    f = open(HOME / name, "a")
    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return f


def members(project, *, allow_paused=False, allow_stopped=False):
    directory = OLD if project.startswith("t07web") else JOB / "target"
    require(
        directory.resolve() == directory and directory.is_dir(),
        "unexpected project path",
    )
    require(re.fullmatch("t07(?:ce|web)[0-9a-f]{16}", project), "invalid project")
    result = {}
    ids = docker(
        "ps", "-aq", "--filter", "label=" + PREFIX + "project=" + project
    ).splitlines()
    require(ids, "no installation")
    net = project + "_thingspanel_network"
    require(
        docker("network", "inspect", net, "--format", "{{.Internal}}") == "true",
        "unsafe network",
    )
    require(len(ids) == 20, "requires complete isolated installation")
    cfg = iso.yaml.safe_load((directory / "docker-compose.yml").read_bytes())[
        "services"
    ]
    images = {v: k for k, v in PIN.items()}
    require(len(cfg) == 20, "unexpected service count")
    for i in json.loads(docker("inspect", *ids)):
        labels = i["Config"]["Labels"]
        h = i["HostConfig"]
        name = labels[PREFIX + "service"]
        tag = images[cfg[name]["image"].split("@")[1]]
        require(
            labels[PREFIX + "project.working_dir"] == str(directory)
            and i["Image"] == IDS[tag][0]
            and not any(
                m["Type"] == "bind"
                and (m["RW"] or directory not in Path(m["Source"]).resolve().parents)
                for m in i["Mounts"]
            ),
            "installation ownership mismatch",
        )
        if name in ("frontend", "backend", "encore-api", "mosquitto"):
            require(
                tag.endswith(":v1.4.9" if directory == OLD else ":v1.4.11"),
                "wrong version",
            )
        require(allow_paused or not i["State"]["Paused"], "unexpected paused service")
        require(
            labels[PREFIX + "project"] == project
            and name not in result
            and not h["PortBindings"]
            and not h["Privileged"]
            and h["RestartPolicy"]["Name"] == "no"
            and (
                i["State"]["Running"]
                or (
                    allow_stopped
                    and name == "automation-scheduler"
                    and i["State"]["Status"] == "exited"
                )
            )
            and (
                list(i["NetworkSettings"]["Networks"]) == [net]
                or (name == "mosquitto" and h["NetworkMode"].startswith("container:"))
            ),
            "unsafe service " + name,
        )
        require(
            all(
                v["Name"].startswith(project + "_")
                for v in i["Mounts"]
                if v["Type"] == "volume"
            ),
            "unexpected foreign volume",
        )
        result[name] = i["Id"]
    require(set(result) == set(cfg), "incomplete services")
    return result


def db(cid, statement, base="ThingsPanel"):
    return docker(
        "exec",
        "-i",
        cid,
        "psql",
        "-XqAt",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "postgres",
        "-d",
        base,
        data=statement.encode(),
    )


def identity():
    return dict(
        email="lab" + secrets.token_hex(6) + "@example.invalid",
        password="Qa9!" + secrets.token_hex(12),
    )


def install():
    HOME.mkdir(mode=0o700)
    project = "t07web" + secrets.token_hex(8)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    s = dict(project=project, port=port, admin=identity(), create=identity())
    store(s, "installing")
    require(
        all(
            not docker(
                k,
                "ls",
                "-aq" if k == "container" else "-q",
                "--filter",
                "name=" + project,
            )
            for k in ["container", "volume", "network"]
        ),
        "occupied",
    )
    shutil.copytree(ROOT / "legacy", OLD)
    iso.isolate(OLD, project)
    iso.topology(IDS)
    (OLD / ".env").write_text("TP_DATABASE_PASSWORD=" + secrets.token_hex(24) + "\n")
    iso.prepare(fresh=True)
    iso.compose("up", "-d", "--pull", "never")
    s["old"] = members(project)
    s["compose"] = digest(OLD / "docker-compose.yml")
    s["env"] = digest(OLD / ".env")
    store(s, "seeding")
    seed(s)


def seed(s):
    pair, ok = iso.probe(
        s["project"], IDS, "seed", dict(admin=s["admin"], create=s["create"])
    ).splitlines()
    owner, tenant = pair.split()
    s["owner"] = owner
    require(
        ok == "old-read-ok" and re.fullmatch("[a-z0-9-]{1,36}", tenant),
        "tenant creation failed",
    )
    s["tenant"] = tenant
    db(
        s["old"]["postgres"],
        f"""INSERT INTO telemetry_datas(device_id,key,ts,number_v,tenant_id) SELECT 'sample-device','reading',1700000000000000+n,n,'{tenant}' FROM generate_series(1,48) n;""",
    )
    with (HOME / "access.json").open("x") as f:
        json.dump({k: s[k] for k in ["port", "admin", "create"]}, f)
    store(s, "legacy")
    print("http://127.0.0.1:" + str(s["port"]))


def validate_old(s):
    require(
        (OLD / "VERSION").read_text().strip() == "v1.4.9"
        and digest(OLD / "docker-compose.yml") == s["compose"]
        and digest(OLD / ".env") == s["env"]
        and members(s["project"]) == s["old"],
        "source drift",
    )
    require(
        s["project"].startswith("t07web")
        and re.fullmatch("[0-9a-f-]{36}", s["owner"])
        and re.fullmatch("[0-9a-f]{8}", s["tenant"]),
        "invalid source identity",
    )
    pg = s["old"]["postgres"]
    require(
        db(pg, "SELECT version_number FROM sys_version") == "25"
        and db(pg, "SHOW server_version_num").startswith("14"),
        "unsupported schema",
    )
    require(
        db(
            pg,
            "SELECT count(*) FROM users WHERE authority='TENANT_ADMIN' AND id='"
            + s["owner"]
            + "' AND tenant_id='"
            + s["tenant"]
            + "'",
        )
        == "1",
        "tenant mismatch",
    )
    return pg


BACKUP = """set -eu
work=$(mktemp -d)
trap 'if test -f "$work/base/postmaster.pid"; then pg_ctl -D "$work/base" -m fast -w stop >/dev/null || exit 1; fi; rm -rf "$work"' EXIT
pg_basebackup -h /var/run/postgresql -U postgres -D "$work/base" -c fast -X stream -w
pg_verifybackup "$work/base" >/dev/null
pg_ctl -D "$work/base" -l "$work/log" -o "-c listen_addresses='' -k $work -p 55435 -c archive_mode=off" -w start >/dev/null
export PGHOST="$work" PGPORT=55435
(
@SNAP@
) > "$work/checksums"
cmp - "$work/checksums"
pg_ctl -D "$work/base" -m fast -w stop >/dev/null
LC_ALL=C pg_controldata "$work/base" | grep -Eq '^Database cluster state: +shut down$'
tar -C "$work/base" -cf - .
"""


def backup(s):
    pg = validate_old(s)
    require(shutil.disk_usage(HOME).free > 2**30, "insufficient space")
    dest = COPY.parent / ("snapshot-" + secrets.token_hex(6))
    dest.mkdir()
    with (dest / "pg.tar").open("xb") as stream:
        sp.run(
            [
                "docker",
                "exec",
                "-i",
                "-u",
                "postgres",
                pg,
                "sh",
                "-ec",
                BACKUP.replace("@SNAP@", SNAP),
            ],
            input=("\n".join(s["baseline"]) + "\n").encode(),
            check=True,
            stdout=stream,
            stderr=sp.PIPE,
        )
        os.fsync(stream.fileno())
    keys = {
        "TP_DATABASE_PASSWORD",
        "TP_NATIVE_DB_PASSWORD",
        "TP_NOTIFICATION_KEYRING_B64",
        "METADATA_CREDENTIAL_KEYRING_B64",
        "TP_NOTIFICATION_SMTP_ADAPTER_TOKEN",
        "TP_NOTIFICATION_UNIPUSH_ADAPTER_TOKEN",
        "TP_NOTIFICATION_WEBHOOK_ADAPTER_TOKEN",
    }
    env = dict(
        row.split("=", 1)
        for row in (OLD / ".env").read_text().splitlines()
        if "=" in row and not row.startswith("#")
    )
    (dest / "keys.json").write_text(json.dumps({k: env[k] for k in keys}))
    (dest / "admin.json").write_text(json.dumps(s["admin"]))
    data = dict(
        product="community",
        version="v1.4.9",
        architecture="arm64",
        backend=next(v for k, v in PIN.items() if k.endswith("/thingspanel-go:v1.4.9")),
        postgres=14,
        scope="sanitized-cold-pg",
        tenant=s["tenant"],
        owner=s["owner"],
        archive=digest(dest / "pg.tar"),
        keyring=digest(dest / "keys.json"),
        admin=digest(dest / "admin.json"),
    )
    (dest / "manifest.json").write_text(json.dumps(data))
    s["manifest"] = digest(dest / "manifest.json")
    iso.source(dest, s["manifest"])
    dest.rename(COPY)
    store(s, "backed-up")


def stage(*args):
    program = """import sys,pathlib
root=pathlib.Path.cwd()
sys.path[:0]=[str(root),str(root/'config/native')]
import isolated as iso
iso.main(root,iso.FILES['config/native/update.py'],sys.argv[1:])
"""
    sp.run(
        [sys.executable, "-IB", "-c", program, args[0], JOB, *args[1:]],
        check=True,
        cwd=ROOT,
        stdin=sp.DEVNULL,
    )


def rehearse(s):
    if JOB.exists() and not (JOB / "state.json").is_file():
        store(s, "changed")
        raise RuntimeError("计划中断，保留现场，重试会重新生成备份")
    if not JOB.exists():
        stage("plan", COPY, s["manifest"])
    plan = read(JOB)
    spec = json.loads((JOB / "plan.json").read_bytes())
    require(
        spec["manifest"] == s["manifest"]
        and spec["directory"] == str(COPY)
        and (not s.get("plan") or s["plan"] == plan["plan"])
        and digest(JOB / "plan.json") == plan["plan"],
        "plan drift",
    )
    s["plan"] = plan["plan"]
    if plan["phase"] in ("copying", "migrating"):
        store(s, "changed")
        raise RuntimeError("预演中断，保留现场，重试会重新生成备份")
    if plan["phase"] in ("starting", "rehearsed"):
        require(plan["project"].startswith("t07ce"), "wrong target")
        try:
            members(plan["project"])
        except RuntimeError:
            store(s, "changed")
            raise
    store(s, "preview")
    if plan["phase"] == "planned":
        stage("rehearse", s["plan"])
    elif plan["phase"] == "starting":
        stage("recover", s["plan"])
    require(read(JOB)["phase"] == "rehearsed", "preserve incomplete preview")
    store(s, "ready")


# Only one local gateway can serve the deployment. No ports are published on either stack.
RELAY = r"""
import sys,json,http.client,base64
for line in sys.stdin:
    try:
        method,path,headers,data=json.loads(line)
        c=http.client.HTTPConnection('frontend',8080,timeout=10)
        c.request(method,path,base64.b64decode(data),headers)
        r=c.getresponse()
        print(json.dumps([r.status,r.getheaders(),base64.b64encode(r.read()).decode()]),flush=True)
        c.close()
    except Exception:
        print('[502, [], ""]',flush=True)
"""


def owned(s):
    require(
        s["project"].startswith("t07web")
        and members(s["project"], allow_paused=True) == s["old"],
        "old project or IDs changed",
    )
    if s["phase"] == "active":
        require(
            (HOME / "granted").read_text() == s["plan"]
            and s["new_project"].startswith("t07ce")
            and members(s["new_project"], allow_stopped=True) == s["new"],
            "unconfirmed grant",
        )
    else:
        require(not (HOME / "granted").exists(), "old route denied after grant")


def discover():
    # A separately installed lab can be handed over without controller state.
    require(
        not (HOME / "granted").exists()
        and not list(HOME.glob("round-*"))
        and not (HOME / "upgrade").exists(),
        "prior attempt found",
    )
    access = HOME / "access.json"
    require(
        access.resolve() == access and not access.stat().st_mode & 0o077,
        "private local accounts required",
    )
    port = json.loads(access.read_bytes())
    require(set(port) == {"admin", "create", "port"}, "unexpected local accounts")
    tag = docker(
        "ps",
        "--filter",
        "label=" + PREFIX + "project.working_dir=" + str(OLD),
        "--filter",
        "label=" + PREFIX + "service=postgres",
        "--format",
        '{{.Label "com.docker.compose.project"}}',
    )
    require(re.fullmatch("t07web[0-9a-f]{16}", tag), "unknown installation")
    old = members(tag)
    email = port["create"]["email"]
    require(
        re.fullmatch("[a-z0-9.-]+@example[.]invalid", email), "synthetic account only"
    )
    owner, tenant = db(
        old["postgres"],
        "SELECT id,tenant_id FROM users WHERE authority='TENANT_ADMIN' AND email='"
        + email
        + "'",
    ).split("|")
    s = dict(
        **port,
        old=old,
        project=tag,
        owner=owner,
        tenant=tenant,
        env=digest(OLD / ".env"),
        compose=digest(OLD / "docker-compose.yml"),
    )
    validate_old(s)
    store(s, "legacy")


def serve(s):
    import base64
    from http.server import BaseHTTPRequestHandler, HTTPServer

    url = "127.0.0.1:" + str(s["port"])

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if (
                self.headers.get("Host") != url
                or self.headers.get("Origin", "http://" + url) != "http://" + url
                or not self.path.startswith("/")
                or self.path.startswith("//")
                or self.headers.get("Transfer-Encoding")
            ):
                return self.send_error(403)
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= 1048576:
                return self.send_error(413)
            data = base64.b64encode(self.rfile.read(size)).decode()
            with open(HOME / "gate", "a") as gate:
                try:
                    fcntl.flock(gate, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    return self.send_error(503)
                st = read(HOME)
                if st["phase"] in BLOCK:
                    return self.send_error(503)
                if self.command == "POST" and self.path.split("?")[0] not in [
                    "/api/v1/login",
                    "/api/v1/logout",
                    "/api/v1/user/logout",
                ]:
                    return self.send_error(403)
                project = (
                    st["new_project"] if st["phase"] == "active" else st["project"]
                )
                cls = type(self)
                if cls.destination != project or cls.worker.poll() is not None:
                    paths(st)
                    owned(st)
                    cls.close_worker()
                    net = project + "_thingspanel_network"
                    require(
                        docker("network", "inspect", net, "--format", "{{.Internal}}")
                        == "true",
                        "unsafe network",
                    )
                    cls.worker = sp.Popen(
                        [
                            "docker",
                            "run",
                            "--rm",
                            "--pull",
                            "never",
                            "-i",
                            "--network",
                            net,
                            IDS["python:3.12-alpine"][0],
                            "python3",
                            "-I",
                            "-c",
                            RELAY,
                        ],
                        stdin=sp.PIPE,
                        stdout=sp.PIPE,
                    )
                    cls.destination = project
                headers = {
                    k: v
                    for k, v in self.headers.items()
                    if k.lower()
                    in (
                        "host",
                        "authorization",
                        "x-token",
                        "content-type",
                        "cookie",
                        "accept",
                        "accept-language",
                        "token",
                        "x-tenant-id",
                    )
                }
                cls.worker.stdin.write(
                    json.dumps([self.command, self.path, headers, data]).encode()
                    + b"\n"
                )
                cls.worker.stdin.flush()
                status, h, body = json.loads(cls.worker.stdout.readline())
                self.send_response(status)
                for k, v in h:
                    if k.lower() in (
                        "content-type",
                        "content-encoding",
                        "set-cookie",
                        "content-disposition",
                        "last-modified",
                        "etag",
                    ):
                        self.send_header(k, v)
                    if (
                        k.lower() == "location"
                        and v.startswith("/")
                        and not v.startswith("//")
                    ):
                        self.send_header(k, v)
                self.send_header("Cache-Control", "no-store")
                self.send_header(
                    "X-Trial-Version",
                    "v1.4.11" if st["phase"] == "active" else "v1.4.9",
                )
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self' data: blob: 'unsafe-inline' 'unsafe-eval'; connect-src 'self'; frame-src 'self' blob:; form-action 'self'",
                )
                self.end_headers()
            self.wfile.write(base64.b64decode(body))

        do_POST = do_GET
        worker = None
        destination = None
        timeout = 15

        @classmethod
        def close_worker(cls):
            if cls.worker:
                cls.worker.stdin.close()
                cls.worker.wait(timeout=15)
                cls.worker = None
                cls.destination = None

    with lock("server"), HTTPServer(("127.0.0.1", s["port"]), Gateway) as http:
        print("http://" + url, flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            Gateway.close_worker()


# Compare all application data, sequences and Timescale chunks against the source before backup.
# Do not silently discard late writes. The test only supports a quiescent, bounded fixture.
SNAP = """set -eu
set -o pipefail
(
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
names="ThingsPanel automation device_metadata notification connector_runtime"
jobs=""
for name in $names; do
  (pg_dump -U postgres -d "$name" -a -n public -n thingsvis -n _timescaledb_internal | sha256sum > "$dir/$name") &
  jobs="$jobs $!"
done
for pid in $jobs; do wait "$pid"; done
for name in $names; do cat "$dir/$name"; done
)
"""


def snapshot(pg):
    rows = docker("exec", pg, "sh", "-ec", SNAP).splitlines()
    require(
        len(rows) == 5 and all(re.fullmatch("[0-9a-f]{64}  -", x) for x in rows),
        "incomplete data scan",
    )
    return rows


HISTORY = """set -eu
set -o pipefail
psql -U postgres -XqAt -d ThingsPanel -v ON_ERROR_STOP=1 -c 'SELECT count(*) FROM telemetry_datas'
psql -U postgres -XqAt -d ThingsPanel -v ON_ERROR_STOP=1 -c 'COPY (SELECT * FROM telemetry_datas ORDER BY device_id,key,ts) TO STDOUT' | sha256sum
"""


def history(pg):
    return parse_history(docker("exec", pg, "sh", "-ec", HISTORY).splitlines())


def parse_history(lines):
    count, sha = lines
    require(count.isdigit() and re.fullmatch("[a-f0-9]{64}  -", sha), "invalid history")
    return count + "|" + sha.split()[0]


def visible(s):
    require(s["phase"] not in BLOCK, "access frozen")
    if s["phase"] == "active":
        require(members(s["new_project"]) == s["new"], "target changed")
        return s["new"]["postgres"]
    return validate_old(s)


def status(s):
    print(s["phase"], "http://127.0.0.1:" + str(s["port"]))
    if s["phase"] not in BLOCK:
        print("history", history(visible(s)))


def record(s, n):
    require(re.fullmatch("[1-9][0-9]{0,7}", n), "expected positive event number")
    with open(HOME / "gate", "a") as gate:
        fcntl.flock(gate, fcntl.LOCK_SH)
        s = read(HOME)
        paths(s)
        owned(s)
        pg = visible(s)
        require(re.fullmatch("[0-9a-f]{8}", s["tenant"]), "bad tenant")
        db(
            pg,
            f"""INSERT INTO telemetry_datas(device_id,key,ts,number_v,tenant_id)
        VALUES('sample-device','reading',1700000000000000+{n},{n},'{s["tenant"]}') ON CONFLICT DO NOTHING;""",
        )
        require(
            db(
                pg,
                f"SELECT count(*) FROM telemetry_datas WHERE device_id='sample-device' AND key='reading' AND ts=1700000000000000+{n} AND number_v={n} AND tenant_id='{s['tenant']}'",
            )
            == "1",
            "event conflict",
        )
        print("history", history(pg))


BLOCK = {"installing", "seeding", "fencing", "frozen"}

FENCE = """set -eu
cd "$PGDATA"
test ! -e pg_hba.pre-cut
cp -p pg_hba.conf pg_hba.pre-cut
{ echo 'host all all 0.0.0.0/0 reject'; echo 'host all all ::0/0 reject'; cat pg_hba.pre-cut; } > pg_hba.next
chmod 600 pg_hba.next
mv pg_hba.next pg_hba.conf
pg_ctl reload >/dev/null
for n in $(seq 1 40); do
    if LC_ALL=C psql -w -U postgres -h 127.0.0.1 -c 'SELECT 1' 2>&1 |grep -q 'pg_hba.conf rejects'; then exit 0; fi
    sleep .05
done
exit 1
"""
UNFENCE = """set -eu
cd "$PGDATA"
if test -f pg_hba.pre-cut; then mv pg_hba.pre-cut pg_hba.conf; pg_ctl reload; fi
"""


def processes(s):
    return [cid for name, cid in s["old"].items() if name != "postgres"]


def sealed(pg):
    return (
        db(
            pg,
            """SELECT count(*) FROM pg_hba_file_rules WHERE line_number IN (1,2) AND auth_method='reject' AND error IS NULL;
    SELECT count(*) FROM pg_stat_activity WHERE client_addr IS NOT NULL;""",
            "postgres",
        )
        == "2\n0"
    )


def resume_old(s, phase):
    owned(s)
    pg = s["old"]["postgres"]
    docker("exec", "-u", "postgres", pg, "sh", "-ec", UNFENCE)
    paused = [
        i["Id"]
        for i in json.loads(docker("inspect", *processes(s)))
        if i["State"]["Paused"]
    ]
    if paused:
        docker("unpause", *paused)
    validate_old(s)
    store(s, phase)


def drift(s):
    if snapshot(s["old"]["postgres"]) != s["baseline"]:
        store(s, "changed")
        raise RuntimeError(
            "旧库有新增或变更，保留旧版。重新执行 upgrade 生成独立备份。"
        )


def elapsed(start):
    used = (time.monotonic() - start) * 1000
    require(0 <= used < 30000, "超过硬时限，保留现场")
    return used


def fence_and_scan(pg):
    # One exec keeps the database fence and both session checks adjacent to the scan.
    sql = """psql -XqAt -v ON_ERROR_STOP=1 -U postgres -d postgres -c """
    check = (
        sql
        + """ "SELECT count(*) FROM pg_hba_file_rules WHERE line_number IN (1,2) AND auth_method='reject' AND error IS NULL UNION ALL SELECT count(*) FROM pg_stat_activity WHERE client_addr IS NOT NULL;" """
    )
    terminate = (
        sql
        + ' "SELECT pg_terminate_backend(pid,1500) FROM pg_stat_activity WHERE client_addr IS NOT NULL" >/dev/null'
    )
    command = "\n".join(
        ["set -eu", "(" + FENCE + ")", terminate, check, SNAP, HISTORY, check]
    )
    result = docker("exec", "-u", "postgres", pg, "sh", "-ec", command).splitlines()
    require(
        len(result) == 11 and result[:2] == result[-2:] == ["2", "0"], "旧端连接未封闭"
    )
    return result[2:7], parse_history(result[7:9])


def timeout(signum, frame):
    raise TimeoutError("停写超时，冻结入口")


def switch(s):
    pg = validate_old(s)
    require(
        s["new_project"].startswith("t07ce")
        and read(JOB)["project"] == s["new_project"]
        and read(JOB)["phase"] == "verified"
        and read(JOB)["plan"] == s["plan"] == digest(JOB / "plan.json")
        and members(s["new_project"]) == s["new"],
        "target drift",
    )
    drift(s)
    with lock("gate"):
        previous = signal.signal(signal.SIGALRM, timeout)
        start = time.monotonic()
        signal.setitimer(signal.ITIMER_REAL, 30)
        try:
            store(s, "fencing")
            docker("pause", *processes(s))
            checks, old_history = fence_and_scan(pg)
            if checks != s["baseline"]:
                resume_old(s, "changed")
                raise RuntimeError("旧版写入已保留，请重新升级")
            require(old_history == history(s["new"]["postgres"]), "history drift")
            require(sealed(pg), "old connections revived")
            s["pause_ms"] = round(elapsed(start), 3)
            with (HOME / "granted").open("x") as f:
                f.write(s["plan"])
                f.flush()
                os.fsync(f.fileno())
            elapsed(start)
            store(s, "active")
            s["pause_ms"] = round(elapsed(start), 3)
            iso.save(HOME, s)
            elapsed(start)
        except BaseException as err:
            if isinstance(err, TimeoutError) or (HOME / "granted").exists():
                store(s, "frozen")
            elif s["phase"] == "fencing":
                resume_old(s, "staged")
            raise
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
    print("pause_ms", s["pause_ms"], "target_met", s["pause_ms"] <= 5000, flush=True)


def verify(s):
    require(sealed(s["old"]["postgres"]), "old fence lost")
    require(
        read(JOB)["plan"] == s["plan"] == digest(JOB / "plan.json")
        and read(JOB)["phase"] == "verified"
        and read(JOB)["project"] == s["new_project"]
        and members(s["new_project"], allow_stopped=True) == s["new"],
        "target incomplete",
    )
    stage("recover", s["plan"])
    require(sealed(s["old"]["postgres"]), "old write protection lost")
    status(s)
    if s["pause_ms"] > 5000:
        raise RuntimeError("已切换，超出 5 秒目标，需复核")


def paths(s):
    global COPY, JOB
    run = HOME / s.get("run", ".")
    require(
        run.resolve() == run
        and (
            run == HOME
            or (run.parent == HOME and re.fullmatch("round-[0-9a-f]{12}", run.name))
        ),
        "unsafe run path",
    )
    COPY = run / "backup"
    JOB = run / "upgrade"
    require(COPY.resolve() == COPY and JOB.resolve() == JOB, "linked working directory")


def upgrade(s):
    paths(s)
    if s["phase"] == "active":
        return verify(s)
    if s["phase"] == "fencing":
        resume_old(s, "staged")
    if s["phase"] in ("legacy", "changed"):
        pg = validate_old(s)
        for key in ("plan", "new", "new_project"):
            s.pop(key, None)
        s["run"] = "round-" + secrets.token_hex(6)
        paths(s)
        JOB.parent.mkdir()
        s["baseline"] = snapshot(pg)
        print("社区版 v1.4.9 → v1.4.11，正在校验完整备份", flush=True)
        backup(s)
    if s["phase"] in ("backed-up", "preview"):
        drift(s)
        rehearse(s)
    if s["phase"] == "ready":
        drift(s)
        print("备份位置", COPY, "计划摘要", s["plan"])
        if (
            input(
                "预演通过。确认切换当前隔离安装？输入 YES 继续，其他输入保留旧版 "
            ).strip()
            != "YES"
        ):
            print("已取消，旧版继续运行")
            return
        store(s, "approved")
    if s["phase"] == "approved":
        drift(s)
        state = read(JOB)
        require(state["project"].startswith("t07ce"), "invalid target")
        members(state["project"], allow_stopped=True)
        stage("execute" if state["phase"] == "rehearsed" else "recover", s["plan"])
        state = read(JOB)
        require(state["phase"] == "verified", "restart verification required")
        s["new_project"] = state["project"]
        s["new"] = members(s["new_project"])
        store(s, "staged")
    require(s["phase"] == "staged", "保留现场，未确认写权，不能重放")
    switch(s)
    verify(s)


def main(args):
    global HOME, OLD
    os.umask(0o077)
    require(args, "需要 install / open / account / status / record / upgrade")
    op = args.pop(0)
    require(
        op in ("install", "open", "account", "status", "record", "upgrade"),
        "unknown operation",
    )
    n = args.pop(0) if op == "record" and args else ""
    if args:
        HOME = Path(args.pop(0)).absolute()
    require(not args and HOME == HOME.resolve(), "invalid directory or arguments")
    OLD = HOME / "v149"
    check()
    if op == "install":
        return install()
    require(
        HOME.is_dir()
        and HOME.stat().st_uid == os.getuid()
        and not HOME.stat().st_mode & 0o077,
        "private installation required",
    )
    if not (HOME / "state.json").exists():
        with lock("operation"):
            discover()
    s = read(HOME)
    paths(s)
    owned(s)
    if op == "open":
        return serve(s)
    if op == "status":
        return status(s)
    if op == "record":
        return record(s, n)
    if op == "account":
        require(sys.stdout.isatty(), "请仅在本机终端查看")
        print(s["admin"]["email"], s["admin"]["password"])
        return
    with lock("operation"):
        s = read(HOME)
        paths(s)
        owned(s)
        upgrade(s)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (Exception, KeyboardInterrupt) as e:
        print(
            "操作中止，现场已保留。",
            str(e) if isinstance(e, RuntimeError) else type(e).__name__,
            file=sys.stderr,
        )
        raise SystemExit(1)
