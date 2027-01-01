"""Extra acceptance on the retained isolated project. No device runtime or delivery."""

import fcntl
import hashlib
import json
import os
import re
import subprocess as sp
import sys
import time
from pathlib import Path

CLIENT = r"""
import hashlib,json,sys,time,threading,queue,urllib.request as u,urllib.error as e
source=json.loads(sys.stdin.readline())
class Local(u.HTTPRedirectHandler):
    def redirect_request(self,*args):return None
client=u.build_opener(u.ProxyHandler({}),Local)
def call(path,payload=None,key=None,token=None):
    headers={'Content-Type':'application/json'}
    if token:headers['Authorization']='Bearer '+token
    if key:headers['Idempotency-Key']=key
    route=path if path.startswith('automation-core/') else 'api/'+path
    req=u.Request('http://frontend:8080/'+route,data=json.dumps(payload).encode() if payload else None,headers=headers)
    try:
        with client.open(req,timeout=8) as r:
            body=json.load(r)
            return r.status,body.get('data',body)
    except e.HTTPError as exc:return exc.code,{}
    except (OSError,ValueError):return 0,{}
def login():
    status,data=call('v1/login',source['owner'])
    if status!=200 or not data.get('token'):raise RuntimeError('owner login')
    return data['token']
def health():
    code,user=call("v1/login",source["admin"])
    assert code==200 and user["token"]
    status,data=call("v2/notification-plugins",token=user["token"])
    assert status==200
    items=data["items"]
    required={"thingspanel.smtp","thingspanel.unipush","thingspanel.legacywebhook"}
    return {name: next((x['health'] for x in items if x.get('pluginId')==name and x.get('health') in ['healthy','unconfigured','unhealthy']),'unknown') for name in sorted(required)}
if source.get("positive"):
    import datetime as dt
    token=login()
    device=source["device"]
    code,d=call('v2/devices/'+device,token=token)
    if code!=200 or d["id"]!=device or d["activationState"]!="inactive" or d["administrativeState"]!="disabled" or d.get("runtimeRef"):
        raise RuntimeError("not isolated fixture")
    key='isolated-'+source['plan'][:20]+'-wait'
    definition=dict(kind='scene',mode='single',scope='rule',freshness=dict(max_age='10m',max_gap='10m'),
        targets=dict(device_ids=[device]),steps=[dict(kind='wait',wait='1s')])
    code,rule=call('automation-core/v1/rules',dict(name=key,request_id=key,enabled=True,definition=definition),token=token)
    if code not in (200,201):raise RuntimeError("rule "+str(code))
    due=dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=10)
    code,schedule=call('automation-core/v1/schedules',dict(rule_id=rule["id"],kind="once",run_at=due.isoformat(),timezone="UTC",misfire_policy="run_once",enabled=True),token=token)
    if code not in (200,201):raise RuntimeError("schedule "+str(code))
    route='automation-core/v1/schedules/'+schedule["id"]+'/fires'
    start=time.monotonic()
    while time.monotonic()-start<120:
        code,events=call(route,token=token)
        if code!=200:raise RuntimeError("fires "+str(code))
        fires=events["fires"] or []
        if fires and fires[0]["state"] in ("done","failed","skipped"):
            print(json.dumps(dict(fires=len(fires),state=fires[0]["state"],elapsed=round(time.monotonic()-start,2))),flush=True)
            if len(fires)!=1 or fires[0]["state"]!="done" or not fires[0].get("run_id") or dt.datetime.now(dt.timezone.utc)<due:raise RuntimeError("unexpected fire")
            break
        time.sleep(2)
    else:raise RuntimeError("no terminal fire")
    sys.exit(0)
if source.get("inspect"):
    samples=[]
    for i in range(5):
        started=time.monotonic()
        current=health()
        samples.append(current)
        print(json.dumps(dict(sample=i+1,elapsed_ms=round((time.monotonic()-started)*1000),statuses=current)),flush=True)
        time.sleep(1)
    ready=all(set(s.values())=={"healthy"} for s in samples)
    print(json.dumps(dict(all_healthy=ready,delivery=False)),flush=True)
    sys.exit(0 if ready else 2)
token=login()
checks={"plugins_before":health()}
for name in ('notification-plugins','notification-groups','devices'):
    status,data=call('v2/'+name,token=token)
    checks[name]=status
print(json.dumps(checks),flush=True)
pending=queue.Queue()
def feed():
    for i in range(12):
        pending.put(i)
        time.sleep(.35)
threading.Thread(target=feed,daemon=True).start()
ids=set()
retries=0
for _ in range(12):
    i=pending.get(timeout=10)
    key='isolated-'+source['plan'][:20]+'-'+str(i)
    body={'name':key,'deviceKind':'standalone','initialAdministrativeState':'disabled','deviceParameters':{}}
    for j in range(120):
        code,d=call('v2/devices',body,key,token)
        if code in [200,201]:break
        if code not in [0,401,502,503,504]:raise RuntimeError('create '+str(code))
        retries+=1
        time.sleep(1)
        if code==401:
            try:token=login()
            except RuntimeError:continue
    else:raise RuntimeError('backlog')
    assert d['id'] not in ids and d['activationState']=='inactive' and d['administrativeState']=='disabled' and not d.get('runtimeRef')
    ids.add(d['id'])
    if i==0:
        print('first committed',flush=True)
        assert sys.stdin.readline().strip()=='paused'
        import datetime as dt
        definition=dict(kind='scene',mode='single',scope='rule',
            freshness=dict(max_age='10m',max_gap='10m'),
            targets=dict(device_ids=[d['id']]),steps=[dict(kind='wait',wait='1s')])
        code,rule=call('automation-core/v1/rules',dict(name=key,request_id=key,enabled=True,definition=definition),token=token)
        result={'rule':code}
        schedule=None
        if code in [200,201] and rule.get('id'):
            due=dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=5)
            code,schedule=call('automation-core/v1/schedules',dict(rule_id=rule['id'],kind='once',run_at=due.isoformat(),timezone='UTC',misfire_policy='run_once',enabled=True),token=token)
            result['schedule']=code
            if code in [200,201] and schedule.get('id'):
                time.sleep(6)
                route='automation-core/v1/schedules/'+schedule['id']+'/fires'
                code,events=call(route,token=token)
                assert code==200 and 'fires' in events and not events['fires']
                result['due_while_paused']=True
                result['task']=hashlib.sha256((rule['id']+':'+schedule['id']).encode()).hexdigest()
        print(json.dumps(result),flush=True)
        assert sys.stdin.readline().strip()=='continue'
    for j in range(120):
        code,again=call('v2/devices',body,key,token)
        if code in [200,201]:break
        if code not in [0,401,502,503,504]:raise RuntimeError('retry '+str(code))
        retries+=1
        time.sleep(1)
        if code==401:
            try:token=login()
            except RuntimeError:continue
    assert again.get('id')==d['id']
assert sys.stdin.readline().strip()=="restarted"
for i in range(90):
    try:
        token=login()
        after=health()
        break
    except (RuntimeError,AssertionError):time.sleep(1)
else:raise RuntimeError("post-restart health")
for device in ids:
    status,d=call('v2/devices/'+device,token=token)
    assert status==200 and d['id']==device and d['activationState']=='inactive'
print(json.dumps(dict(unique=len(ids),retried=len(ids),unavailable=retries,runtime=False,plugins_after=after)),flush=True)
print('backend ready',flush=True)
assert sys.stdin.readline().strip()=='resumed'
if result.get('due_while_paused'):
    deadline=time.monotonic()+90
    for attempt in range(60):
        if time.monotonic()>deadline:raise RuntimeError('fire deadline')
        code,events=call(route,token=token)
        fires=events.get('fires') or []
        if fires and fires[0]['state'] in ('done','failed','skipped'):break
        time.sleep(1)
    else:raise RuntimeError('no terminal fire')
    time.sleep(7)
    code,events=call(route,token=token)
    assert code==200 and len(events['fires'])==1 and events['fires'][0]['id']==fires[0]['id']
    assert events['fires'][0]['state']==fires[0]['state'] and events['fires'][0]['run_id']==fires[0]['run_id']
    result['receipt']=hashlib.sha256((fires[0]['id']+':'+fires[0]['run_id']).encode()).hexdigest()
    result.update(fires=1,done=fires[0]['state']=='done',run=bool(fires[0].get('run_id')))
print(json.dumps(result),flush=True)
assert result.get('done') and result.get('run')
assert checks['plugins_before']==after
assert all(v=='healthy' for v in after.values())
assert all(checks[k]==200 for k in ('notification-plugins','notification-groups','devices'))
"""


def docker(*args):
    return sp.check_output(
        ["docker", *args], stderr=sp.DEVNULL, text=True, timeout=180
    ).strip()


def terminal_result(rows):
    if len(rows) != 1:
        raise RuntimeError("missing or repeated occurrence")
    row = rows[0]
    if row["linked"] is not True or row["finished"] is not True or row["pending"] != 0:
        raise RuntimeError("inconsistent run")
    if (
        (row["fire"], row["run"]) == ("done", "succeeded")
        and row["steps"] == 1
        and row["in_time"] is True
        and row["wait_only"] is True
    ):
        return "completed"
    if (
        (row["fire"], row["run"]) == ("skipped", "expired")
        and row["budget"]
        and row["steps"] == 0
    ):
        return "expired_without_execution"
    raise RuntimeError("unexpected schedule outcome")


def recovery_check(inspected, pin, evidence, positive=False, paused=None):
    ids = {
        x["Config"]["Labels"]["com.docker.compose.service"]: x["Id"] for x in inspected
    }
    scheduler = ids["automation-scheduler"]

    # Check two snapshots separated by a real tick. A stale file survives restart.
    def snapshot():
        query = f"""
        SELECT json_build_object('fire',f.state,'run',r.status,'attempt',f.attempt,
            'linked',f.run_id=r.id AND r.trigger_event_id=f.id AND f.tenant_id=r.tenant_id AND a.tenant_id=r.tenant_id,
            'finished',r.finished_at IS NOT NULL,'budget',r.reason_code='run_budget_exceeded',
            'steps',(SELECT count(*) FROM auto_steps WHERE run_id=r.id),
            'in_time',r.finished_at<r.deadline AND r.started_at>=f.scheduled_for,
            'wait_only',(SELECT bool_and(kind='wait') FROM auto_steps WHERE run_id=r.id),
            'pending',(SELECT count(*) FROM auto_run_timers WHERE run_id=r.id AND state='pending'),
            'task',encode(sha256(convert_to(a.id || ':' || f.schedule_id,'UTF8')),'hex'),
            'identity',encode(sha256(convert_to(f.id || ':' || r.id,'UTF8')),'hex'))
        FROM auto_rules a LEFT JOIN auto_schedule_fires f ON f.rule_id=a.id
        LEFT JOIN auto_runs r ON r.rule_id=a.id WHERE a.name='isolated-{pin[:20]}-{"wait" if positive else "0"}'
        """
        raw = docker(
            "exec",
            "-e",
            "PGOPTIONS=-c default_transaction_read_only=on",
            ids["postgres"],
            "psql",
            "-XqAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-d",
            "automation",
            "-c",
            query,
        )
        return [json.loads(line) for line in raw.splitlines()]

    first = snapshot()
    docker(
        "exec",
        scheduler,
        "sh",
        "-ec",
        """
        last=$(stat -c %Y /tmp/last-tick-ok)
        for n in $(seq 1 30); do
            sleep 1
            if [ "$(stat -c %Y /tmp/last-tick-ok)" -gt "$last" ]; then exit 0; fi
        done
        exit 1
    """,
    )
    second = snapshot()
    if (
        first != second
        or docker("inspect", "--format", "{{.State.Running}}", scheduler) != "true"
    ):
        raise RuntimeError("unstable recovery")
    outcome = terminal_result(second)
    if paused is not None:
        before, after = paused
        if not (
            before.get("due_while_paused") is True
            and before["task"] == after["task"] == second[0]["task"]
            and after["receipt"] == second[0]["identity"]
            and after["fires"] == 1
            and after["done"]
            and outcome == "completed"
        ):
            raise RuntimeError("paused task identity drift")
        evidence(
            dict(
                same_task=True,
                new_heartbeat=True,
                outcome=outcome,
                steps=second[0]["steps"],
                delivery=False,
            )
        )
        return
    evidence(
        dict(
            new_heartbeat=True,
            outcome=outcome,
            attempt=second[0]["attempt"],
            steps=second[0]["steps"],
            delivery=False,
            check="passed" if outcome == "completed" else "blocked",
        )
    )
    if outcome != "completed":
        raise SystemExit(2)


def main(job, pin, inspect=False, recovery=False, positive=False):
    if not docker(
        "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
    ).startswith("unix:///") or os.getenv("DOCKER_HOST"):
        raise RuntimeError("local Docker only")
    if (
        job.resolve() != job
        or job.stat().st_uid != os.getuid()
        or job.stat().st_mode & 0o077
    ):
        raise RuntimeError("private job required")
    lock = os.open(job, os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    state = json.loads((job / "state.json").read_bytes())
    raw = (job / "plan.json").read_bytes()
    plan = json.loads(raw)
    project = state["project"]
    if not (
        re.fullmatch("t07ce[a-f0-9]{16}", project)
        and state["phase"] == "verified"
        and pin == state["plan"] == hashlib.sha256(raw).hexdigest()
        and plan["project"] == project
        and plan["method"] == "linux-cold-pg-v1"
        and plan["product"] == "community"
        and plan["source"] == "v1.4.9"
        and plan["target"] == "v1.4.11"
        and not plan["delivery"]
        and not state["delivery"]
        and state["compose"]
        == hashlib.sha256((job / "target/docker-compose.yml").read_bytes()).hexdigest()
        and state["env"]
        == hashlib.sha256((job / "target/.env").read_bytes()).hexdigest()
    ):
        raise RuntimeError("not verified")
    net = project + "_thingspanel_network"
    if docker("network", "inspect", net, "--format", "{{.Internal}}") != "true":
        raise RuntimeError("not isolated")
    expected = state["services"]
    ids = docker(
        "ps", "-q", "--filter", "label=com.docker.compose.project=" + project
    ).split()
    if len(ids) != 20 or len(ids) != len(expected):
        raise RuntimeError("incomplete services")
    inspected = json.loads(docker("inspect", *ids))
    broker = next(
        row["Id"]
        for row in inspected
        if row["Config"]["Labels"]["com.docker.compose.service"] == "broker-owner"
    )
    for entry in inspected:
        labels = entry["Config"]["Labels"]
        host = entry["HostConfig"]
        if (
            entry["Image"] != expected[labels["com.docker.compose.service"]]
            or labels["com.docker.compose.project.working_dir"] != str(job / "target")
            or host["PortBindings"]
            or host["RestartPolicy"]["Name"] != "no"
            or any(m["Destination"] == "/var/run/docker.sock" for m in entry["Mounts"])
            or (
                set(entry["NetworkSettings"]["Networks"]) != {net}
                and not (
                    host["NetworkMode"] == "container:" + broker
                    and labels["com.docker.compose.service"] == "mosquitto"
                )
            )
        ):
            raise RuntimeError("isolation drift")
    cid = docker(
        "ps",
        "-q",
        "--filter",
        "label=com.docker.compose.project=" + project,
        "--filter",
        "label=com.docker.compose.service=backend",
    )
    item = json.loads(docker("inspect", cid))[0]
    if (
        set(item["NetworkSettings"]["Networks"]) != {net}
        or item["Image"] != state["services"]["backend"]
        or item["HostConfig"]["PortBindings"]
    ):
        raise RuntimeError("backend drift")
    admin_path = Path(plan["directory"]) / "admin.json"
    manifest = (admin_path.parent / "manifest.json").read_bytes()
    if (
        hashlib.sha256(manifest).hexdigest() != plan["manifest"]
        or hashlib.sha256(admin_path.read_bytes()).hexdigest()
        != json.loads(manifest)["admin"]
    ):
        raise RuntimeError("identity drift")
    admin = json.loads(admin_path.read_bytes())
    if not admin["email"].endswith("@example.invalid"):
        raise RuntimeError("test identity required")
    owner = json.loads((job / "new.json").read_bytes())
    if not owner["email"].endswith("@example.invalid"):
        raise RuntimeError("test account required")
    attempt = job / ("runtime-" + str(time.time_ns()) + ".jsonl")

    def evidence(data):
        with attempt.open("a") as log:
            log.write(json.dumps(data, sort_keys=True) + "\n")
            log.flush()
            os.fsync(log.fileno())
        print(json.dumps(data), flush=True)

    evidence(
        dict(
            plan=pin,
            mode="positive"
            if positive
            else "recovery"
            if recovery
            else "health"
            if inspect
            else "runtime",
            delivery=False,
        )
    )
    if recovery:
        return recovery_check(inspected, pin, evidence)
    device = None
    if positive:
        pg = next(
            i["Id"]
            for i in inspected
            if i["Config"]["Labels"]["com.docker.compose.service"] == "postgres"
        )
        device = docker(
            "exec",
            "-e",
            "PGOPTIONS=-c default_transaction_read_only=on",
            pg,
            "psql",
            "-XqAt",
            "-U",
            "postgres",
            "-d",
            "automation",
            "-c",
            f"""
          SELECT definition#>>'{{targets,device_ids,0}}' FROM auto_rules
          WHERE name='isolated-{pin[:20]}-0' AND NOT EXISTS(
           SELECT 1 FROM auto_rules WHERE name='isolated-{pin[:20]}-wait')
        """,
        )
        if not re.fullmatch("[a-fA-F0-9-]{36}", device):
            raise RuntimeError("missing fixture or repeated positive test")
    with sp.Popen(
        [
            "docker",
            "run",
            "--pull",
            "never",
            "--rm",
            "-i",
            "--network",
            net,
            plan["images"]["python:3.12-alpine"][0],
            "python3",
            "-I",
            "-c",
            CLIENT,
        ],
        stdin=sp.PIPE,
        stdout=sp.PIPE,
        text=True,
    ) as proc:
        proc.stdin.write(
            json.dumps(
                dict(
                    owner=owner,
                    admin=admin,
                    plan=pin,
                    inspect=inspect,
                    positive=positive,
                    device=device,
                )
            )
            + "\n"
        )
        proc.stdin.flush()
        if inspect or positive:
            for row in proc.stdout:
                evidence(json.loads(row))
            result = proc.wait(timeout=90)
            if positive and result == 0:
                return recovery_check(inspected, pin, evidence, True)
            evidence(dict(check="blocked" if result else "passed", delivery=False))
            raise SystemExit(result)
        evidence(json.loads(proc.stdout.readline()))
        if proc.stdout.readline().strip() != "first committed":
            raise RuntimeError("probe failed")
        scheduler = docker(
            "ps",
            "-q",
            "--filter",
            "label=com.docker.compose.project=" + project,
            "--filter",
            "label=com.docker.compose.service=automation-scheduler",
        )
        sched = json.loads(docker("inspect", scheduler))[0]
        if (
            set(sched["NetworkSettings"]["Networks"]) != {net}
            or sched["Image"] != state["services"]["automation-scheduler"]
            or sched["HostConfig"]["PortBindings"]
            or sched["HostConfig"]["RestartPolicy"]["Name"] != "no"
        ):
            raise RuntimeError("scheduler drift")

        def send(marker):
            proc.stdin.write(marker + "\n")
            proc.stdin.flush()

        docker("stop", "-t", "30", scheduler)
        try:
            if docker("inspect", "--format", "{{.State.ExitCode}}", scheduler) != "0":
                raise RuntimeError("scheduler did not drain")
            send("paused")
            before = json.loads(proc.stdout.readline())
            evidence(before)
            print("restarting isolated backend", flush=True)
            with sp.Popen(
                ["docker", "restart", "-t", "25", cid], stdout=sp.DEVNULL
            ) as restart:
                send("continue")
                if restart.wait(timeout=180):
                    raise RuntimeError("restart failed")
            send("restarted")
            evidence(json.loads(proc.stdout.readline()))
            if proc.stdout.readline().strip() != "backend ready":
                raise RuntimeError("backend unverified")
        finally:
            docker("start", scheduler)
        docker(
            "exec",
            scheduler,
            "sh",
            "-ec",
            """
        old=$(stat -c %Y /tmp/last-tick-ok 2>/dev/null || echo 0)
        for n in $(seq 1 30); do
            sleep 1
            now=$(stat -c %Y /tmp/last-tick-ok 2>/dev/null || echo 0)
            if [ "$now" -gt "$old" ]; then exit 0; fi
        done
        exit 1
        """,
        )
        send("resumed")
        after = json.loads(proc.stdout.readline())
        evidence(after)
        recovery_check(inspected, pin, evidence, paused=(before, after))
        if proc.wait(timeout=180):
            evidence(dict(check="blocked", delivery=False))
            raise RuntimeError("failed across restart")
        evidence(dict(check="passed", delivery=False))


if __name__ == "__main__":
    if len(sys.argv) != 3 and not (
        len(sys.argv) == 4 and sys.argv[3] in ("--health", "--recovery", "--positive")
    ):
        raise SystemExit("JOB PLAN_SHA [--health|--recovery|--positive]")
    os.umask(0o077)
    main(
        Path(sys.argv[1]).absolute(),
        sys.argv[2],
        sys.argv[3:] == ["--health"],
        sys.argv[3:] == ["--recovery"],
        sys.argv[3:] == ["--positive"],
    )
