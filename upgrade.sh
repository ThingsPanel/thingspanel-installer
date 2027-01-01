#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# ThingsPanel All-in-One — 升级脚本
# 同版签名维护: ./upgrade.sh v1.4.11
# 隔离副本: ./upgrade.sh --isolated-install plan JOB COPY MANIFEST_SHA
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

INSTALL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="ThingsPanel/thingspanel-installer"
RAW_BASE="https://install.thingspanel.io"
UPDATE_ENGINE_SHA256="f6e1b76d89422eaa55ff11547b9f1c6c4df62fe1eefe3ac87ff6c51a6b474416"

RED='\033[0;31m'; YELLOW='\033[1;33m'; GREEN='\033[0;32m'
BLUE='\033[0;34m'; BOLD='\033[1m'; RESET='\033[0m'

info()    { echo -e "${BLUE}[INFO]${RESET}  $*"; }
success() { echo -e "${GREEN}[OK]${RESET}    $*"; }
warn()    { echo -e "${YELLOW}[WARN]${RESET}  $*"; }
error()   { echo -e "${RED}[ERROR]${RESET} $*" >&2; exit 1; }
step()    { echo -e "\n${BOLD}▶ $*${RESET}"; }

run_safe_update() {
    command -v python3 >/dev/null 2>&1 || error "升级需要 Python 3；现有配置未修改。"
    python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' || error "升级需要 Python 3.8 或更新版本；现有配置未修改。"
    local engine="$INSTALL_DIR/config/native/update.py" temporary=""
    if [ -f "$engine" ] && python3 - "$engine" "$UPDATE_ENGINE_SHA256" <<'PY'
import hashlib, pathlib, sys
sys.exit(0 if hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest() == sys.argv[2] else 1)
PY
    then
        :
    else
        temporary="$(mktemp -d "${TMPDIR:-/tmp}/thingspanel-updater.XXXXXX")"
        engine="$temporary/update.py"
        for attempt in 1 2 3 4 5; do
            if command -v curl >/dev/null 2>&1; then
                curl -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 180 "$RAW_BASE/config/native/update.py" -o "$engine" && [ -s "$engine" ] && break
            elif command -v wget >/dev/null 2>&1; then
                wget -q --https-only --tries=1 --timeout=180 -O "$engine" "$RAW_BASE/config/native/update.py" && [ -s "$engine" ] && break
            else
                rm -rf "$temporary"
                error "需要 curl 或 wget；现有配置未修改。"
            fi
            if [ "$attempt" -eq 5 ]; then
                rm -rf "$temporary"
                error "更新器下载失败；现有配置未修改。"
            fi
            warn "更新器下载中断，稍后重试。"
            sleep "$((attempt * 2))"
        done
        if ! python3 - "$engine" "$UPDATE_ENGINE_SHA256" <<'PY'
import hashlib, pathlib, sys
sys.exit(0 if hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest() == sys.argv[2] else 1)
PY
        then
            rm -rf "$temporary"
            error "更新器内容与本入口固定摘要不一致；现有配置未修改。"
        fi
    fi
    local args=(--root "$INSTALL_DIR" --base-url "$RAW_BASE" --expected-version "$TARGET_VERSION")
    if [ -n "${TP_PLUGIN_TRUST_ROOT:-}" ]; then args+=(--plugin-trust-root "$TP_PLUGIN_TRUST_ROOT"); fi
    # Signed releases: a trust root is supplied out of band (never from the payload).
    if [ -n "${TP_RELEASE_TRUST_ROOT:-}" ]; then args+=(--release-trust-root "$TP_RELEASE_TRUST_ROOT"); fi
    if [ "${TP_REQUIRE_SIGNED_RELEASE:-}" = "1" ]; then args+=(--require-signed-release); fi
    if [ -n "${TP_REVOKED_VERSIONS:-}" ]; then
        for revoked in ${TP_REVOKED_VERSIONS//,/ }; do args+=(--revoked-version "$revoked"); done
    fi
    if ! python3 "$engine" "${args[@]}"; then
        [ -z "$temporary" ] || rm -rf "$temporary"
        error "升级未完成；请保留 .thingspanel-update 中的恢复记录。"
    fi
    [ -z "$temporary" ] || rm -rf "$temporary"
}

check_existing_thingsvis_database() {
    command -v python3 >/dev/null 2>&1 || error "检查已有安装的数据源需要 Python 3；旧配置未修改。"
    python3 - "$INSTALL_DIR/docker-compose.yml" <<'PY' || error "无法读取已有 Compose 配置；旧配置未修改。"
import os, stat, sys
try:
    path = sys.argv[1]
    if not stat.S_ISREG(os.lstat(path).st_mode): raise ValueError('not a regular file')
    with open(path, 'rb') as stream: stream.read(1)
except (OSError, ValueError):
    sys.exit(1)
PY
    if ! (set -o pipefail; cd "$INSTALL_DIR" && { rendered=$(docker compose config --format json 2>/dev/null) || rendered=$(docker compose config --no-interpolate --format json 2>/dev/null); } && printf '%s' "$rendered" | python3 -c '
import json, sys
from urllib.parse import urlsplit

def environment(value):
    if isinstance(value, dict): return value
    if isinstance(value, list):
        result = {}
        for item in value:
            if not isinstance(item, str) or "=" not in item: raise ValueError()
            key, val = item.split("=", 1)
            if key in result: raise ValueError()
            result[key] = val
        return result
    raise ValueError()

try:
    services = json.load(sys.stdin)["services"]
    vis = environment(services["thingsvis-server"]["environment"])
    backend = environment(services["backend"]["environment"])
    url = vis.get("DATABASE_URL")
    if not isinstance(url, str): raise ValueError()
    parsed_url = urlsplit(url)
    if parsed_url.scheme not in ("postgres", "postgresql") or not parsed_url.hostname or "$" in parsed_url.hostname: raise ValueError()
    required = ("GOTP_DB_PSQL_HOST", "GOTP_DB_PSQL_PORT", "GOTP_DB_PSQL_USERNAME", "GOTP_DB_PSQL_DBNAME")
    if any(not isinstance(backend.get(key), (str, int)) or not str(backend[key]).strip() or "$" in str(backend[key]) for key in required): raise ValueError()
    if backend["GOTP_DB_PSQL_HOST"] == "postgres" and not isinstance(services.get("postgres"), dict): raise ValueError()
    selectors = ("GOTP_DB_PSQL_DBTYPE", "GOTP_DB_DRIVER", "GOTP_DB_PROVIDER", "GOTP_DB_TYPE", "DB_DRIVER", "DB_PROVIDER", "DB_TYPE", "DATABASE_TYPE", "DATABASE_PROVIDER", "DATABASE_DRIVER")
    for key, value in backend.items():
        name = str(key).upper()
        if name.startswith(("GOTP_DB_MYSQL_", "GOTP_DB_MARIADB_")) and value not in (None, ""): raise ValueError()
        if name in selectors and str(value).lower() not in ("postgres", "postgresql", "pg"): raise ValueError()
        if name == "DATABASE_URL" and (not isinstance(value, str) or urlsplit(value).scheme not in ("postgres", "postgresql")): raise ValueError()
    sys.exit(0)
except Exception:
    sys.exit(1)
'); then
        error "无法确认已有平台和 ThingsVis 使用受支持的 PostgreSQL 配置；旧配置未修改。"
    fi
}

main() {
    echo -e "${BOLD}ThingsPanel — 升级程序${RESET}"
    echo ""

    [ "$#" -le 1 ] || error "升级参数过多，未下载或修改任何文件。"
    [[ "${1:-}" =~ ^v[0-9]+([.][0-9]+){2,3}$ ]] || error "已有安装须指定已核验版本，跨版本请用 --isolated-install plan。"
    [ "$1" = v1.4.11 ] || error "跨版本升级请先核验独立副本。"
    [ -n "${TP_RELEASE_TRUST_ROOT:-}" ] && [ -f "$TP_RELEASE_TRUST_ROOT" ] || error "同版维护需要独立核准的发行公钥。"
    export TP_REQUIRE_SIGNED_RELEASE=1
    check_existing_thingsvis_database
    python3 -IB - "$INSTALL_DIR" <<'GUARD' || error "当前 Compose、容器或镜像版本与受支持的安装不一致。"
import json,os,subprocess as sp,sys
os.chdir(sys.argv[1])
def read(*args):
    return sp.check_output(["docker",*args],stderr=sp.DEVNULL,timeout=60)
def require(ok):
    if not ok: raise ValueError()
try:
    cfg=json.loads(read("compose","config","--format","json"))
    expected={}
    for image,names in {
        "vue":"frontend",
        "go":"backend automation-scheduler notification-smtp notification-unipush notification-webhook notification-dingtalk notification-aliyunsms notification-aliyunvoice notification-wecom notification-manager",
        "encore":"encore-api notification-core",
        "mosquitto":"broker-owner mosquitto",
    }.items():
        for svc in names.split():
            expected[svc]="registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-"+image+":v1.4.11"
    require(all(cfg["services"][s]["image"]==v for s,v in expected.items()))
    pins={'registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-go:v1.4.11': 'sha256:a01dae111e1e8cb07ea119e4609e59bb16655115cee2a763de10797bdd0d9059', 'registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-encore:v1.4.11': 'sha256:893eef2bd582ed97288e79855f42545c590edfda4b74a1abad03c55b9a8237b1', 'registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-vue:v1.4.11': 'sha256:abba6b8378a403c1751554bd73e9a8d6b28930877a53cd98fd3024264b95b5f9', 'registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-mosquitto:v1.4.11': 'sha256:bad06794a32e37c6b917f62f2569fc5bbcbabd20f2e653ec71a7570a0cb0e0e0'}
    active={}
    for image,info in zip(pins,json.loads(read("image","inspect",*pins))):
        require(image.split(":")[0]+"@"+pins[image] in info["RepoDigests"])
        active[image]=info["Id"]
    ids=read("compose","ps","-aq").decode().split()
    require(bool(ids))
    seen=set()
    for item in json.loads(read("inspect",*ids)):
        labels=item["Config"]["Labels"]
        name=labels["com.docker.compose.service"]
        require(labels["com.docker.compose.project"]==cfg["name"])
        require(name in cfg["services"] and name not in seen)
        require(item["Config"]["Image"]==cfg["services"][name]["image"])
        if name in expected: require(item["Image"]==active[expected[name]])
        seen.add(name)
    require(set(expected)<=seen)
except Exception:
    sys.exit(1)
GUARD
    [ ! -f "$INSTALL_DIR/.env" ] || ! grep -Eq '^[[:space:]]*(export[[:space:]]+)?TP_[A-Z_]*IMAGE[[:space:]]*=' "$INSTALL_DIR/.env" || error "镜像覆盖需要独立副本核验。"
    ! env | grep -Eq '^TP_[A-Z_]*IMAGE=' || error "镜像覆盖需要独立副本核验。"

    TARGET_VERSION="${1:-}"
    info "目标版本: $TARGET_VERSION"

    step "暂存并验证完整配置，随后在同一锁内升级"
    run_safe_update
    success "升级完成！当前版本: $TARGET_VERSION"

    echo ""
    echo -e "${GREEN}✓ ThingsPanel 已成功升级到 ${BOLD}${TARGET_VERSION}${RESET}"
    echo ""
}

# Local Linux Docker database lane. Never invoke download/activation on this branch.
isolated_docker() {
    python3 -IB - "$INSTALL_DIR" "$UPDATE_ENGINE_SHA256" "$@" <<'PYTHON'
import ast,fcntl,hashlib,io,json,os,re,subprocess as sp,sys,tarfile,time
from pathlib import Path

def need(ok,msg):
    if not ok: raise SystemExit(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
def output(*args):
    return sp.check_output(args,timeout=240).strip()
def docker(*args):return output("docker",*args)
def save(state):
    tmp=job/(".tmp-"+os.urandom(8).hex())
    with tmp.open("x") as out:
        json.dump(state,out,sort_keys=True)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp,job/"state.json")
    os.fsync(lock)

os.umask(0o077)
root,pin,*args=sys.argv[1:]
need(len(args) in (2,3),"usage: --isolated-docker plan|status|rehearse|execute|recover JOB [PLAN_SHA256]")
op=args[0]
need(op in ("plan","status","rehearse","execute","recover"),"unsupported operation")
need(len(args)==(2 if op in ("plan","status") else 3),"wrong arguments")
job=Path(args[1]).absolute()
if op=="plan":job.mkdir(mode=0o700)
need(job.resolve()==job and job.is_dir() and job.stat().st_uid==os.getuid() and not job.stat().st_mode&0o077,"private job directory required")
lock=os.open(job,os.O_RDONLY)
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
if op!="plan":
    st=json.loads((job/"state.json").read_text())
    if op=="status":
        print(json.dumps(st));sys.exit(0)
    need(st["plan"]==args[2],"wrong plan")
need(not os.getenv("DOCKER_HOST") or os.environ["DOCKER_HOST"].startswith("unix:///"),"local socket required")
endpoint=docker("context","inspect","--format","{{.Endpoints.docker.Host}}").decode()
need(endpoint.startswith("unix:///"),"remote context denied")
engine=(Path(root)/"config/native/update.py").read_bytes()
need(sha(engine)==pin,"untrusted updater")
voucher=next(ast.literal_eval(n.value) for n in ast.parse(engine).body if isinstance(n,ast.Assign) and getattr(n.targets[0],"id","")=="VOUCHER_148_SQL")
prefix="registry.cn-hangzhou.aliyuncs.com/thingspanel/"
tags=["thingspanel-go:v1.4.9","thingspanel-go:v1.4.11","timescaledb:14"]
images=[]
for tag in tags:
    item=json.loads(docker("image","inspect",prefix+tag))[0]
    need(item["Os"]=="linux" and item["Architecture"] in ("arm64","amd64"),"unsupported image")
    images.append([tag,item["Id"],item["Architecture"]])
need(len({i[2] for i in images})==1,"architecture mismatch")
plan=dict(method="isolated-docker-db-v1",images=images,engine=pin,entry=sha((Path(root)/"upgrade.sh").read_bytes()),product="community",network="none",source="synthetic",delivery=False)
raw=json.dumps(plan,sort_keys=True).encode()
key=sha(raw)
if op=="plan":
    (job/"plan.json").write_bytes(raw)
    save(dict(plan=key,phase="planned",attempt=0))
    print(key);sys.exit(0)
need(raw==(job/"plan.json").read_bytes() and st["plan"]==key,"input changed")
phase=st["phase"]
if op=="execute" and phase=="completed":sys.exit(0)
need((op,phase) in {("rehearse","planned"),("recover","running"),("recover","failed"),("execute","rehearsed")},"invalid phase")
st.update(phase="running",attempt=st["attempt"]+1)
save(st)
def scripts(image,pin):
    cid=docker("create","--network","none","--pull","never","--label","t07.job="+key,image).decode()
    need(re.fullmatch("[0-9a-f]{64}",cid),"unexpected id")
    try:
        data=sp.check_output(["docker","cp",cid+":/go/src/app/sql","-"],timeout=240)
        sql={}
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            for m in tar:
                if m.isfile() and re.fullmatch(r"sql/[^/]+[.]sql",m.name):
                    name=m.name[4:]
                    need(name not in sql,"duplicate SQL")
                    sql[name]=tar.extractfile(m).read()
        need(sha("".join(k+":"+sha(sql[k])+"\n" for k in sorted(sql)).encode())==pin,"SQL history drift")
        return sql
    finally:docker("rm","-v",cid)
try:
    old=scripts(images[0][1],"83afeac83c462c4858e9f7169d1cb744ab2c934739ff9debf4cabdefda4c7015")
    new=scripts(images[1][1],"ea30b8dd4f83e48275ce8d8675f453f10ba89e1c4876383fe658c456724313ca")
    need(all(new.get(k)==v for k,v in old.items()),"history changed")
    baseline=b"\n".join(old[str(i)+".sql"] for i in [*range(1,26),33,34,35])
    steps=b"\n".join([voucher,new["session_epoch.sql"],new["check_session_epoch.sql"]])
    script=r"""
set -euo pipefail
umask 077
cd /tmp
trap 'for d in old new; do if test -f "$d/postmaster.pid"; then pg_ctl -D "$d" -w -m immediate stop >/dev/null; fi; done' EXIT
export PGUSER=postgres PGDATABASE=ThingsPanel
for d in old new;do
  initdb -U postgres -D "$d" --no-locale -E UTF8 >/dev/null
  echo "listen_addresses=''
unix_socket_directories='/tmp/$d'
shared_preload_libraries='timescaledb'
timescaledb.telemetry_level='off'
shared_buffers='24MB'" >> "$d/postgresql.conf"
  pg_ctl -D "$d" -l "$d/server.log" -w start >/dev/null
  export PGHOST=/tmp/$d
  createdb ThingsPanel
  psql -XqAt -v ON_ERROR_STOP=1 -c 'CREATE EXTENSION IF NOT EXISTS timescaledb'
done
q(){ PGHOST=/tmp/"$1" psql -XqAt -v ON_ERROR_STOP=1 "${@:2}"; }
q old <<'SOURCE' >/dev/null
CREATE TABLE casbin_rule(id bigserial PRIMARY KEY,ptype varchar(100),v0 varchar(100),v1 varchar(100),v2 varchar(100),v3 varchar(100),v4 varchar(100),v5 varchar(100));
CREATE TABLE sys_version(version_number INT PRIMARY KEY,version varchar(255) NOT NULL);
INSERT INTO sys_version VALUES(25,'fixture');
@SOURCE@
INSERT INTO users(id,tenant_id,authority,email,phone_number,password) VALUES('a','a','TENANT_ADMIN','a@example.invalid','a','!');
INSERT INTO devices(id,tenant_id,device_number,voucher) VALUES('d','a','test-1','disabled');
INSERT INTO telemetry_datas(device_id,tenant_id,key,ts,number_v) SELECT 'd','a','x',1700000000000+i,i FROM generate_series(1,500) i;
SOURCE
PGHOST=/tmp/old pg_dump -Fc -f /tmp/base
q new -c 'SELECT timescaledb_pre_restore()' >/dev/null
pg_restore --exit-on-error -d ThingsPanel /tmp/base
q new -c 'SELECT timescaledb_post_restore()' >/dev/null
for i in 1 2; do
q new <<'UPGRADE'
@TARGET@
UPGRADE
done
test "$(q new -c "SELECT auth_version FROM users WHERE id='a'")" = 1
test "$(q new -c "SELECT data_type FROM information_schema.columns WHERE table_schema='public' AND table_name='service_access' AND column_name='voucher'")" = text
check(){ q "$1" -c "COPY (SELECT * FROM telemetry_datas ORDER BY device_id,key,ts) TO STDOUT" | sha256sum; }
test "$(check old)" = "$(check new)"
test "$(q new -c 'SELECT count(*) FROM telemetry_datas')" = 500
echo "baseline=500 voucher=text epoch=1 replay=verified"
if [ '@MODE@' = execute ];then
 PGAPPNAME=t07_stale q old -c 'SELECT pg_sleep(180)' >/tmp/stale 2>&1 &
 stale=$!
 for attempt in {1..50};do
   test "$(q old -d postgres -c "SELECT count(*) FROM pg_stat_activity WHERE application_name='t07_stale'")" = 1 && break
   sleep .1
 done
 q old -d postgres -c 'ALTER DATABASE "ThingsPanel" ALLOW_CONNECTIONS false'
 test "$(q old -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name='t07_stale'")" = t
 if wait "$stale"; then exit 11; fi
 if q old -c 'SELECT 1' 2>/tmp/reject; then exit 12; fi
 grep -q 'not currently accepting connections' /tmp/reject
 echo 'stale=terminated reconnect=denied'
 q new -c "INSERT INTO telemetry_datas(device_id,tenant_id,key,ts,number_v) VALUES('d','a','x',1700000000501,501)"
 pg_ctl -D new -w -m immediate restart -l new/server.log >/dev/null
 test "$(q new -c 'SELECT count(*) FROM telemetry_datas')" = 501
 test "$(q old -d postgres -c "SELECT datallowconn FROM pg_database WHERE datname='ThingsPanel'")" = f
 echo "postgrant=501 restart=verified restore_old=forbidden"
fi
""".replace("@SOURCE@",baseline.decode()).replace("@TARGET@",steps.decode()).replace("@MODE@",op)
    cid=docker("create","-i","--network","none","--pull","never","--user","postgres","--tmpfs","/tmp:rw,exec,size=700m,mode=1777","--no-healthcheck","--label","t07.job="+key,"--entrypoint","bash",images[2][1],"-s").decode()
    need(re.fullmatch("[0-9a-f]{64}",cid),"unexpected runner")
    try:
        with (job/("attempt-%d.log"%st["attempt"])).open("xb") as log:
            sp.run(["docker","start","-ai",cid],input=script.encode(),stdout=log,stderr=sp.STDOUT,timeout=480,check=True)
        need(docker("inspect","--format","{{.State.ExitCode}}",cid)==b"0","runner failed")
    finally:docker("rm","-fv",cid)
    st["phase"]="completed" if op=="execute" else "rehearsed"
except BaseException:
    st["phase"]="failed"
    raise
finally:save(st)
print(json.dumps(st))
PYTHON
}

case "${1:-}" in
    --isolated-install)
        shift
        exec python3 -IB - "$INSTALL_DIR" "$UPDATE_ENGINE_SHA256" "$@" <<'INSTALL'
import sys,hashlib,pathlib
root=pathlib.Path(sys.argv[1])
helper=root/'config/native/isolated.py'
body=helper.read_bytes()
if hashlib.sha256(body).hexdigest()!='84f8cec7e1a6e2877505955ed5af87da178b684319784a46a739da9f7b657d05':raise SystemExit('untrusted isolated helper')
exec(compile(body,str(helper),'exec'))
main(root,sys.argv[2],sys.argv[3:])
INSTALL
        ;;
    --isolated-docker) shift; isolated_docker "$@"; exit $? ;;
    -*) error "未知升级参数，未下载或修改任何文件。" ;;
esac

main "$@"
