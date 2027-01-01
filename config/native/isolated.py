"""Run the shipped native preparation in a private Docker Compose project."""

import hashlib
import importlib.util
import json
import os
import re
import secrets
import subprocess as sp
from pathlib import Path

import yaml


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def docker(*args, data=None):
    result = sp.run(["docker", *args], input=data, capture_output=True)
    require(result.returncode == 0, "docker " + " ".join(args[:2]) + " failed")
    return result.stdout.decode().strip()


def compose(*args):
    return docker("compose", *args)


def isolate(root, project):
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    require(
        endpoint.startswith("unix:///") and not os.getenv("DOCKER_HOST"),
        "local Docker context required",
    )
    path = os.environ["PATH"]
    home = os.environ["HOME"]
    os.environ.clear()
    os.environ.update(
        PATH=path,
        HOME=home,
        DOCKER_HOST=endpoint,
        COMPOSE_PROJECT_NAME=project,
        COMPOSE_PARALLEL_LIMIT="2",
    )
    os.chdir(root)


def topology(index=None):
    path = Path("docker-compose.yml")
    doc = yaml.safe_load(path.read_bytes())
    doc["networks"] = {"thingspanel_network": {"driver": "bridge", "internal": True}}
    del doc["services"]["tdengine"]
    for name, s in doc["services"].items():
        s.pop("ports", None)
        s.pop("container_name", None)
        s.update(restart="no", pull_policy="never")
        if name == "notification-manager":
            s["volumes"].remove("/var/run/docker.sock:/var/run/docker.sock")
        if s["image"] == "alpine:3.21":
            s["image"] = "public.ecr.aws/docker/library/alpine:3.21"
        if index:
            tag = s["image"].split(":-")[-1].rstrip("}")
            require(tag in index, "unknown target image")
            s["image"] = tag.split(":")[0] + "@" + PINS[tag]
        require(
            list(s.get("networks", {})) == ["thingspanel_network"]
            or s.get("network_mode") == "service:broker-owner",
            "network " + name,
        )
    path.write_text(yaml.safe_dump(doc, sort_keys=False))


def prepare(*, fresh=False):
    spec = importlib.util.spec_from_file_location("prepare", "config/native/prepare.py")
    p = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p)
    original = p.command

    def safe(*args, data=None):
        if args[:2] in [("docker", "run"), ("docker", "create")]:
            args = (*args[:2], "--network", "none", "--pull", "never", *args[2:])
        if "--wait-timeout" in args:
            args = tuple("480" if x == "120" else x for x in args)
        try:
            return original(*args, data=data)
        except RuntimeError:
            if args[:3] != ("docker", "compose", "config"):
                print("failed", *args[:3], flush=True)
            raise

    p.command = safe
    p.check_thingsvis_database(True)
    env = p.configure()
    p.check_thingsvis_database()
    config = json.loads(compose("config", "--format", "json"))
    for s in config["services"].values():
        require(
            not (
                s.get("privileged")
                or s.get("ports")
                or s.get("extra_hosts")
                or s.get("build")
            ),
            "unsafe topology",
        )
        for v in s.get("volumes", []):
            require(
                v["type"] == "volume"
                or (
                    v["type"] == "bind"
                    and v.get("read_only")
                    and Path.cwd() in Path(v["source"]).resolve().parents
                ),
                "unsafe mount",
            )
    print("isolated", len(config["services"]), flush=True)
    cache = Sql()
    p.sql = cache
    try:
        compose("up", "-d", "--wait", "--wait-timeout", "480", "postgres", "redis")
        if not fresh:
            require(
                cache("ThingsPanel", "SELECT version_number FROM sys_version") == "25",
                "unsupported schema",
            )
        p.bootstrap()
        p.refresh(env)
    finally:
        cache.close()
    return p


class Sql:
    def __init__(self):
        self.handles = {}

    def __call__(self, db, sql):
        if db not in self.handles:
            self.handles[db] = sp.Popen(
                [
                    "docker",
                    "compose",
                    "exec",
                    "-T",
                    "postgres",
                    "psql",
                    "-XqAt",
                    "-U",
                    "postgres",
                    "-d",
                    db,
                    "-v",
                    "ON_ERROR_STOP=1",
                ],
                stdin=sp.PIPE,
                stdout=sp.PIPE,
                stderr=sp.DEVNULL,
            )
        h = self.handles[db]
        end = secrets.token_hex(12)
        h.stdin.write((sql + "\n;\n\\echo " + end + "\n").encode())
        h.stdin.flush()
        out = []
        for line in iter(h.stdout.readline, b""):
            if line.strip() == end.encode():
                return b"".join(out).decode().strip()
            out.append(line)
        raise RuntimeError(
            "migration failed in "
            + db
            + " "
            + hashlib.sha256(sql.encode()).hexdigest()[:12]
        )

    def close(self):
        for h in self.handles.values():
            h.stdin.close()
            h.wait(timeout=60)


PINS = {
    "registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-go:v1.4.11": "sha256:a01dae111e1e8cb07ea119e4609e59bb16655115cee2a763de10797bdd0d9059",
    "registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-encore:v1.4.11": "sha256:893eef2bd582ed97288e79855f42545c590edfda4b74a1abad03c55b9a8237b1",
    "registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-vue:v1.4.11": "sha256:abba6b8378a403c1751554bd73e9a8d6b28930877a53cd98fd3024264b95b5f9",
    "registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-mosquitto:v1.4.11": "sha256:bad06794a32e37c6b917f62f2569fc5bbcbabd20f2e653ec71a7570a0cb0e0e0",
    "registry.cn-hangzhou.aliyuncs.com/thingspanel/thingsvis-server:v1.0.23": "sha256:417e88dc078fe14663593dafcda861acba357cb89043d955152f4f582a5d7cd9",
    "registry.cn-hangzhou.aliyuncs.com/thingspanel/thingsvis-studio:v1.0.23": "sha256:38a843026448301dc5d5864f254cd29b2242dca0f7ccf5c773952772e60bc448",
    "registry.cn-hangzhou.aliyuncs.com/thingspanel/redis:6.2.7": "sha256:6c1bfe51a01964eb6b18e5d93548ca998fcbd4533ffc0f9ff7191c4de0b5763f",
    "registry.cn-hangzhou.aliyuncs.com/thingspanel/timescaledb:14": "sha256:6066d80f3dd1c74d871220d0610f1f76cd682450728586592a61986e4476f570",
    "python:3.12-alpine": "sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc",
    "public.ecr.aws/docker/library/alpine:3.21": "sha256:bc21487101ae47172509130ee1092cc273a831968d64b617776d1f69c81e42ab",
}
FILES = {
    "docker-compose.yml": "7847918ee308caa6a059b349f9cc8c191c4bc653241eeff21f75b6606ca31b29",
    "niginx.conf": "51aa880c959aaadae4f3b1c331d7588c217e45d0b15dc8e862d9399a7e0c66d2",
    "config/native/README.md": "0d4395aba3040fdc3149ad9b7187143d032fc67a07de306dff3d0317ba4bbb2e",
    "config/native/aliyunsms-publisher.pub": "73f2af48a7053026a1f2635300d0b7187e1cb1e23fd48061ef465633c9bf2404",
    "config/native/aliyunvoice-publisher.pub": "556e387a243f0c218476663653d251dffd3b8db2bcc4c25ddf49104ad6b800b1",
    "config/native/prepare.py": "39b7d81cd38b13602e6a49377ca6e54de332dc2aa240b9a2251fc93e5b3254ce",
    "config/native/release_manifest.py": "717abbe4a5a52e949042913d5aec5ea349ce41ce1afab814965eecae717b9374",
    "config/native/runtime.encore.json": "41f8ad0e64c9294a2721ae44fb24853eca74ccf7a6f0b83dd52a777ff802f1ff",
    "config/native/runtime.notification.json": "20c0b0f83f0e12094d025284d718103d220996ddd812786f6d3834ba32d21fbe",
    "config/native/tick.sh": "8d9a646c0e924a995dd6da91ecbb554cf6669ec5aed5dc7f1f09d78eb0c0f7a9",
    "config/native/update.py": "f6e1b76d89422eaa55ff11547b9f1c6c4df62fe1eefe3ac87ff6c51a6b474416",
    "config/native/wecom-publisher.pub": "2ae5e44721850dcc19c11a1b51f8df64354de2d06053a5c0c6e04d22636a9321",
}


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def images():
    results = json.loads(docker("image", "inspect", *PINS))
    index = {}
    for name, item in zip(PINS, results):
        require(
            any(d.endswith("@" + PINS[name]) for d in item["RepoDigests"])
            and item["Os"] == "linux"
            and item["Architecture"] in ("arm64", "amd64"),
            "image mismatch " + name,
        )
        index[name] = [item["Id"], item["Architecture"]]
    require(
        len(index) == len(PINS) and len({s[1] for s in index.values()}) == 1,
        "image set mismatch",
    )
    return index


def save(job, state):
    tmp = job / "pending"
    with tmp.open("w") as f:
        json.dump(state, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, job / "state.json")
    fd = os.open(job, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def source(directory, pin):
    import tarfile

    manifest = directory / "manifest.json"
    require(digest(manifest) == pin, "manifest drift")
    m = json.loads(manifest.read_bytes())
    require(
        m
        == dict(
            product="community",
            version="v1.4.9",
            architecture=m["architecture"],
            backend="sha256:eb1409e8804845420f634a74c314ffc6debd580e52c19d4e6ce8cb8d8e7b0281",
            postgres=14,
            scope="sanitized-cold-pg",
            tenant=m["tenant"],
            **({"owner": m["owner"]} if "owner" in m else {}),
            archive=digest(directory / "pg.tar"),
            keyring=digest(directory / "keys.json"),
            admin=digest(directory / "admin.json"),
        ),
        "unsupported source",
    )
    require(re.fullmatch("[a-z0-9-]{1,36}", m["tenant"]), "invalid test tenant")
    if "owner" in m:
        require(
            re.fullmatch("[0-9a-f]{8}", m["tenant"])
            and re.fullmatch("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", m["owner"]),
            "invalid native identity",
        )
    allowed = {
        "TP_DATABASE_PASSWORD",
        "TP_NATIVE_DB_PASSWORD",
        "TP_NOTIFICATION_KEYRING_B64",
        "TP_NOTIFICATION_SMTP_ADAPTER_TOKEN",
        "TP_NOTIFICATION_UNIPUSH_ADAPTER_TOKEN",
        "TP_NOTIFICATION_WEBHOOK_ADAPTER_TOKEN",
        "METADATA_CREDENTIAL_KEYRING_B64",
    }
    keys = json.loads((directory / "keys.json").read_bytes())
    require(
        set(keys) == allowed
        and len({v for k, v in keys.items() if k.endswith("ADAPTER_TOKEN")}) == 3
        and all(re.fullmatch("[a-zA-Z0-9+/=_-]{8,1024}", v) for v in keys.values()),
        "unsupported credentials",
    )
    seen = set()
    with tarfile.open(directory / "pg.tar", "r|") as archive:
        for member in archive:
            path = Path(member.name)
            require(
                not path.is_absolute()
                and ".." not in path.parts
                and (member.isfile() or member.isdir())
                and path not in seen,
                "bad cold archive",
            )
            seen.add(path)
            if path == Path("PG_VERSION"):
                require(
                    archive.extractfile(member).read(10).strip() == b"14",
                    "wrong postgres",
                )
    require(
        {Path("PG_VERSION"), Path("global/pg_control")} <= seen
        and not seen.intersection(
            map(
                Path,
                ["postmaster.pid", "standby.signal", "recovery.signal", "backup_label"],
            )
        ),
        "not an offline PG14 copy",
    )
    return m, keys


def clone(directory, index, project):
    volume = project + "_postgres_data"
    pg = next(v[0] for k, v in index.items() if k.endswith("/timescaledb:14"))
    require(
        not docker("volume", "ls", "-q", "--filter", "name=^" + volume + "$"),
        "volume already exists",
    )
    require(
        docker(
            "volume",
            "create",
            "--label",
            "com.docker.compose.project=" + project,
            "--label",
            "com.docker.compose.volume=postgres_data",
            volume,
        )
        == volume,
        "volume drift",
    )
    with (directory / "pg.tar").open("rb") as f:
        cmd = [
            "docker",
            "run",
            "--network",
            "none",
            "--pull",
            "never",
            "--rm",
            "-i",
            "--mount",
            "type=volume,src=" + volume + ",dst=/copy",
            "--entrypoint",
            "sh",
            pg,
            "-ec",
            """test -z "$(ls -A /copy)"
tar -C /copy -xpf -
LC_ALL=C pg_controldata /copy | grep -Eq '^Database cluster state: +shut down$'""",
        ]
        require(
            sp.run(cmd, stdin=f, capture_output=True).returncode == 0,
            "unsafe or incomplete cold backup",
        )
    print("cold copy restored and shutdown verified", flush=True)


def migrate(p, tenant, owner=None):
    db = Sql()
    try:
        require(
            db("ThingsPanel", "SELECT version_number FROM sys_version") == "25",
            "unsupported schema",
        )
        require(
            db("ThingsPanel", "SELECT count(*) FROM users WHERE authority='SYS_ADMIN'")
            != "0",
            "missing synthetic administrator",
        )
        require(
            db(
                "ThingsPanel",
                "SELECT count(*)=1 AND bool_and(id='"
                + (owner or tenant)
                + "') FROM users WHERE authority='TENANT_ADMIN' AND tenant_id='"
                + tenant
                + "'",
            )
            == "t",
            "old tenant missing",
        )
        db("ThingsPanel", p.update_files().VOUCHER_148_SQL.decode())
        image = json.loads(compose("config", "--format", "json"))["services"][
            "backend"
        ]["image"]
        cid = docker("create", "--network", "none", "--pull", "never", image)
        try:
            for name, pin in [
                (
                    "session_epoch",
                    "fc7c8c056708a9a5cb34d23511e088321c3b06415ef55d9541ae7264513d8fcc",
                ),
                (
                    "check_session_epoch",
                    "48e3cc5e404101dd4e3e1f92f0abc5ec1cfc7f48474fc7012c4dee0fc63e25da",
                ),
            ]:
                path = Path(name + ".sql")
                docker("cp", cid + ":/go/src/app/sql/" + path.name, str(path))
                require(digest(path) == pin, "migration drift")
                db("ThingsPanel", path.read_text())
        finally:
            docker("rm", "-v", cid)
    finally:
        db.close()


PROBE = r"""
import json,urllib.request as u,sys,time,hashlib
cfg=json.loads(sys.stdin.readline())
mode=cfg['mode']
admin=cfg['admin']
headers={'Content-Type':'application/json'}
class Local(u.HTTPRedirectHandler):
    def redirect_request(self,*args):return None
client=u.build_opener(u.ProxyHandler({}),Local)
def call(path,body=None):
    req=u.Request('http://backend:9999/api/v1/'+path,data=json.dumps(body).encode() if body else None,headers=headers)
    with client.open(req,timeout=8) as r:
        obj=json.load(r)
        if r.status!=200 or obj.get('code',0) not in [0,200,'0','200']:raise ValueError(path)
        return obj.get('data',obj)
for i in range(120):
    try:
        state=call('tenant/setup-state')
        break
    except Exception:time.sleep(2)
else:raise RuntimeError('backend timeout')
if mode!='seed':
    import socket
    for i in range(90):
        try:
            for path in ('/api/v1/sys_version','/automation-core/v1/health','/api/v2/notification-groups','/api/v2/devices','/api/v2/device-access-templates','/api/v2/device-groups','/api/v2/device-group-tree'):
                try:r=client.open('http://frontend:8080'+path,timeout=5)
                except u.HTTPError as e:r=e
                with r:
                    assert r.status==(401 if '/v2/' in path else 200)
                    json.load(r)
            for host,port in [('frontend',19090),('frontend',1502),('mosquitto',1883),('thingsvis-server',8000),('thingsvis-studio',3000)]:
                socket.create_connection((host,port),timeout=4).close()
            break
        except Exception:time.sleep(2)
    else:raise RuntimeError('service verification failed')
if mode=='seed' and not state['has_admin']:
    call('tenant/super-admin/init',dict(**admin,confirm_password=admin['password']))
token=call('login',admin)['token']
headers.update({'x-token':token,'Authorization':'Bearer '+token})
assert call('user/detail')['authority']=='SYS_ADMIN'
if mode!='seed':
    required={'thingspanel.smtp','thingspanel.unipush','thingspanel.legacywebhook'}
    for attempt in range(6):
        with client.open(u.Request('http://frontend:8080/api/v2/notification-plugins',headers=headers),timeout=10) as r:
            response=json.load(r)
            items=response.get('data',response)['items']
        statuses={x['pluginId']:x['health'] for x in items if x['pluginId'] in required}
        if set(statuses)==required and set(statuses.values())<={'healthy','unconfigured'}:break
        time.sleep(2)
    else:raise RuntimeError('default plugin health failed')
if mode=='seed' and 'create' in cfg:
    call('user',dict(**cfg['create'],name='Offline tenant',phone_number='2025550103'))
    rows=call('user?email='+cfg['create']['email']+'&page=1&page_size=10')['list']
    assert len(rows)==1 and rows[0]['email']==cfg['create']['email']
    cfg['owner']=rows[0]['id']
    cfg['tenant']=rows[0]['tenant_id']
    print(cfg['owner'],cfg['tenant'])
old=call('user/'+cfg.get('owner',cfg['tenant']))
assert old['id']==cfg.get('owner',cfg['tenant']) and old['tenant_id']==cfg['tenant'] and old['authority']=='TENANT_ADMIN'
if mode in ['write','read']:
    user=cfg['new']
    def find():
        result=call('user?email='+user['email']+'&page=1&page_size=10')
        rows=result['list']
        if rows is None and result['total']==0:return []
        assert isinstance(rows,list) and len(rows)==result['total']
        assert all(x.get('email')==user['email'] and x['authority']=='TENANT_ADMIN' for x in rows)
        return [x['id'] for x in rows]
    if mode=='write' and not find():
        call('user',dict(**user,name='Offline upgrade check',phone_number='2025550104'))
    ids=find()
    assert len(ids)==1
    print(hashlib.sha256(json.dumps([ids,old['id']]).encode()).hexdigest())
else:print('old-read-ok')
"""


def probe(project, idx, mode, cfg):
    network = project + "_thingspanel_network"
    require(
        docker("network", "inspect", network, "--format", "{{.Internal}}") == "true",
        "network drift",
    )
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        network,
        "--pull",
        "never",
        "-i",
        idx["python:3.12-alpine"][0],
        "python3",
        "-I",
        "-c",
        PROBE,
    ]
    res = sp.run(
        cmd,
        input=json.dumps(dict(**cfg, mode=mode)).encode() + b"\n",
        capture_output=True,
    )
    if res.returncode:
        print(
            "probe failure",
            mode,
            hashlib.sha256(res.stderr).hexdigest()[:12],
            flush=True,
        )
        raise RuntimeError("API verification failed")
    return res.stdout.decode().strip()


def scheduler_recoverable(containers, project):
    name = "automation-scheduler"
    item = containers.get(name)
    return bool(
        item
        and {k for k, v in containers.items() if v["State"]["Status"] != "running"}
        == {name}
        and item["State"]["Status"] == "exited"
        and item["State"]["ExitCode"] == 1
        and not item["State"]["OOMKilled"]
        and item["Config"]["Entrypoint"] == ["/bin/sh", "/run/config/tick.sh"]
        and set(item["NetworkSettings"]["Networks"])
        == {project + "_thingspanel_network"}
    )


def inspection_status(job, state):
    checks = []
    for item in sorted(job.glob("runtime-*.jsonl")):
        if item.is_symlink() or not item.is_file() or item.stat().st_size > 65536:
            checks.append("blocked")
            continue
        try:
            rows = [json.loads(line) for line in item.read_bytes().splitlines()]
            if (
                not rows
                or rows[0].get("plan") != state["plan"]
                or rows[-1].get("check") != "passed"
            ):
                checks.append("blocked")
            else:
                checks.append("passed")
        except (ValueError, AttributeError):
            checks.append("blocked")
    return dict(
        state,
        phase_scope="isolated-installation-only",
        delivery=False,
        business_acceptance="blocked",
        runtime_attempts=len(checks),
        incomplete_or_failed=checks.count("blocked"),
    )


def main(root, pin, args):
    import fcntl

    os.umask(0o077)
    require(
        len(args) >= 2,
        "plan JOB COPY MANIFEST_SHA | status JOB | rehearse|execute|recover JOB PLAN_SHA",
    )
    op = args[0]
    sizes = {"plan": 4, "status": 2, "execute": 3, "rehearse": 3, "recover": 3}
    require(sizes.get(op) == len(args), "invalid operation or arguments")
    job = Path(args[1]).absolute()
    if op == "plan":
        job.mkdir(mode=0o700)
    require(
        job.resolve() == job
        and job.is_dir()
        and job.stat().st_uid == os.getuid()
        and not job.stat().st_mode & 0o077,
        "private job required",
    )
    lock = os.open(job, os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if op == "plan":
        directory = Path(args[2]).absolute()
        manifest = args[3]
        project = "t07ce" + secrets.token_hex(8)
    else:
        state = json.loads((job / "state.json").read_bytes())
        if op == "status":
            print(json.dumps(inspection_status(job, state)))
            return
        require(state["plan"] == args[2] == digest(job / "plan.json"), "wrong plan")
        spec = json.loads((job / "plan.json").read_bytes())
        directory = Path(spec["directory"])
        manifest = spec["manifest"]
        project = spec["project"]
    require(re.fullmatch("t07ce[a-f0-9]{16}", project), "invalid project")
    require(
        directory.resolve() == directory
        and directory.is_dir()
        and not directory.stat().st_mode & 0o077
        and directory.stat().st_uid == os.getuid(),
        "private source required",
    )
    require(
        {p.name for p in directory.iterdir() if p.is_file() and not p.is_symlink()}
        == {"manifest.json", "keys.json", "admin.json", "pg.tar"}
        and len(list(directory.iterdir())) == 4,
        "unexpected backup contents",
    )
    require(
        all(digest(root / n) == v for n, v in FILES.items())
        and FILES["config/native/update.py"] == pin,
        "installer drift",
    )
    isolate(job, project)
    m, keys = source(directory, manifest)
    index = images()
    require(m["architecture"] == next(iter(index.values()))[1], "architecture mismatch")
    admin = json.loads((directory / "admin.json").read_bytes())
    require(
        set(admin) == {"email", "password"}
        and re.fullmatch("[a-z0-9.-]+@example[.]invalid", admin["email"]),
        "synthetic identity required",
    )
    expected = dict(
        method="linux-cold-pg-v1",
        project=project,
        manifest=manifest,
        directory=str(directory),
        images=index,
        files=FILES,
        entry=digest(root / "upgrade.sh"),
        product="community",
        target="v1.4.11",
        source="v1.4.9",
        delivery=False,
    )
    if op == "plan":
        (job / "plan.json").write_text(json.dumps(expected, sort_keys=True))
        plan = digest(job / "plan.json")
        save(job, dict(plan=plan, phase="planned", project=project, delivery=False))
        print(plan)
        return
    require(
        expected == spec and project == state["project"], "source or installation drift"
    )
    if op == "execute":
        require(
            state["phase"]
            in {"rehearsed", "granted", "written", "restarted", "verified"},
            "rehearsal required",
        )
    if op == "recover":
        require(
            state["phase"]
            in {"starting", "granted", "written", "restarted", "verified"},
            "no recoverable phase",
        )
    target = job / "target"

    def record(phase):
        state.update(phase=phase)
        save(job, state)
        print(phase, flush=True)

    def validate(repair=False):
        require(
            digest(target / "docker-compose.yml") == state["compose"]
            and digest(target / ".env") == state["env"],
            "project drift",
        )
        status = {}
        containers = {}
        ids = compose("ps", "-aq").splitlines()
        require(len(ids) == len(state["services"]), "incomplete project")
        for item in json.loads(docker("inspect", *ids)):
            svc = item["Config"]["Labels"]["com.docker.compose.service"]
            require(
                item["Config"]["Labels"]["com.docker.compose.project"] == project
                and not item["HostConfig"]["PortBindings"]
                and not any(
                    x["Destination"] == "/var/run/docker.sock" for x in item["Mounts"]
                ),
                "unexpected exposure",
            )
            require(
                item["Image"] == state["services"][svc] and svc not in status,
                "unexpected image",
            )
            containers[svc] = item
            status[svc] = item["State"]["Status"]
        if repair and scheduler_recoverable(containers, project):
            item = containers["automation-scheduler"]
            require(
                digest(target / "config/native/tick.sh")
                == FILES["config/native/tick.sh"],
                "scheduler drift",
            )
            require(
                docker(
                    "network",
                    "inspect",
                    project + "_thingspanel_network",
                    "--format",
                    "{{.Internal}}",
                )
                == "true",
                "not internal",
            )
            require(
                "Automation scheduler request failed"
                in sp.run(
                    ["docker", "logs", "--tail", "3", item["Id"]],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stderr,
                "unknown scheduler exit",
            )
            docker("start", item["Id"])
            # A stale marker from the prior process cannot prove another successful tick.
            docker(
                "exec",
                item["Id"],
                "sh",
                "-ec",
                """
                previous=$(stat -c %Y /tmp/last-tick-ok 2>/dev/null || echo 0)
                for n in $(seq 1 30); do
                    sleep 1
                    current=$(stat -c %Y /tmp/last-tick-ok 2>/dev/null || echo 0)
                    if [ "$current" -gt "$previous" ]; then exit 0; fi
                done
                exit 1
            """,
            )
            print("scheduler restarted", flush=True)
            return validate()
        state["status"] = status
        save(job, state)
        require(
            set(status) == set(state["services"])
            and set(status.values()) == {"running"},
            "service missing or stopped",
        )

    if op == "rehearse":
        require(state["phase"] == "planned", "cannot replay snapshot")
        require(
            not docker(
                "ps", "-aq", "--filter", "label=com.docker.compose.project=" + project
            )
            and not docker("volume", "ls", "-q", "--filter", "name=^" + project)
            and not docker("network", "ls", "-q", "--filter", "name=^" + project),
            "project in use",
        )
        record("copying")
        target.mkdir()
        for n in FILES:
            to = target / n
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes((root / n).read_bytes())
            if n.endswith(".sh"):
                to.chmod(0o700)
        os.chdir(target)
        topology(index)
        (target / ".env").write_text(
            "".join(k + "=" + v + "\n" for k, v in keys.items())
        )
        clone(directory, index, project)
        require(digest(directory / "pg.tar") == m["archive"], "source changed")
        record("migrating")
        p = prepare()
        migrate(p, m["tenant"], m.get("owner"))
        config = json.loads(compose("config", "--format", "json"))
        by_digest = {pin: index[tag][0] for tag, pin in PINS.items()}
        state.update(
            services={
                k: by_digest[s["image"].split("@")[1]]
                for k, s in config["services"].items()
            },
            compose=digest(target / "docker-compose.yml"),
            env=digest(target / ".env"),
        )
        (job / "new.json").write_text(
            json.dumps(
                dict(
                    email="upgrade" + secrets.token_hex(6) + "@example.invalid",
                    password="Qa9!" + secrets.token_hex(12),
                )
            )
        )
        record("starting")
    os.chdir(target)
    cfg = dict(
        tenant=m["tenant"],
        owner=m.get("owner", m["tenant"]),
        admin=admin,
        new=json.loads((job / "new.json").read_bytes()),
    )
    if state["phase"] == "starting":
        require(op in ("recover", "rehearse"), "rehearsal incomplete")
        require(
            digest(target / "docker-compose.yml") == state["compose"]
            and digest(target / ".env") == state["env"],
            "configuration drift",
        )
        compose("up", "-d", "--pull", "never")
        validate()
        require(probe(project, index, "check", cfg) == "old-read-ok", "old read failed")
        compose("exec", "-T", "automation-scheduler", "test", "-f", "/tmp/last-tick-ok")
        count = compose(
            "exec",
            "-T",
            "postgres",
            "psql",
            "-XqAt",
            "-U",
            "postgres",
            "-d",
            "notification",
            "-c",
            "SELECT count(DISTINCT plugin_id) FROM notification_plugin_registrations WHERE plugin_id IN ('thingspanel.smtp','thingspanel.unipush','thingspanel.legacywebhook')",
        )
        require(count == "3", "missing notification registrations")
        state.update(registered=3, routes=7, internal_ports=5)
        record("rehearsed")
        return
    require(op in ("execute", "recover"), "snapshot replay forbidden")
    validate(
        repair=op == "recover"
        and state["phase"] in {"written", "restarted", "verified"}
    )
    if state["phase"] == "rehearsed":
        require(op == "execute", "explicit grant required")
        record("granted")
    if state["phase"] == "granted":
        state["receipt"] = probe(project, index, "write", cfg)
        record("written")
    if state["phase"] == "written":
        compose("restart", "--no-deps", "-t", "25", "backend")
        record("restarted")
    require(state["phase"] in ("restarted", "verified"), "unsafe state")
    require(
        probe(project, index, "read", cfg) == state["receipt"], "post-restart drift"
    )
    validate()
    record("verified")
