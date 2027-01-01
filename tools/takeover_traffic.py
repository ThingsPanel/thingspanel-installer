"""Lab-only credentials and workload. Not an installation input."""

import json, os, re, sys, time, secrets, http.client
from pathlib import Path
from build_trial import iso
from isolated import docker, require


def call(port, route, data=None, token=None, key=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
    headers = {"Content-Type": "application/json"}
    if token:
        headers.update({"Authorization": "Bearer " + token, "x-token": token})
    if key:
        headers["Idempotency-Key"] = key
    conn.request(
        "POST" if data else "GET",
        "/api/" + route,
        json.dumps(data) if data else None,
        headers,
    )
    res = conn.getresponse()
    raw = res.read()
    conn.close()
    obj = json.loads(raw)
    require(
        res.status in (200, 201) and obj.get("code", 0) in (0, 200, "0", "200"),
        route.split("?")[0][:18] + " rejected " + str(res.status),
    )
    return obj.get("data", obj)


def identity():
    return dict(
        email="qa" + secrets.token_hex(9) + "@example.invalid",
        password="Q9!" + secrets.token_hex(12),
    )


def connection(project, site):
    require(
        re.fullmatch("[a-z][a-z0-9_-]{3,35}", project)
        and not os.getenv("DOCKER_HOST")
        and docker(
            "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
        ).startswith("unix:///"),
        "local only",
    )
    gw, pg = json.loads(docker("inspect", project + "-entry", project + "-postgres-1"))
    require(
        gw["Config"]["Image"] == iso.images()["python:3.12-alpine"][0]
        and pg["Config"]["Labels"]["com.docker.compose.project.working_dir"]
        == str(site.resolve())
        and project + "_thingspanel_network" in gw["NetworkSettings"]["Networks"],
        "wrong fixture",
    )
    bound = gw["HostConfig"]["PortBindings"]["8080/tcp"][0]
    require(bound["HostIp"] == "127.0.0.1", "loopback only")
    return int(bound["HostPort"]), pg["Id"]


def sql(pg, q):
    return docker(
        "exec",
        "-i",
        pg,
        "psql",
        "-XqAt",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "postgres",
        "-d",
        "ThingsPanel",
        data=q.encode(),
    )


def seed(site, project, out):
    port, pg = connection(project, site)
    data = dict(
        admin=identity(),
        accounts=[identity(), identity()],
        port=port,
        pg=pg,
        project=project,
    )
    with out.open("x") as f:
        json.dump(data, f)
    provision(data, out)


def provision(d, out):
    port = d["port"]
    admin = d["admin"]
    for _ in range(80):
        try:
            ready = call(port, "v1/tenant/setup-state")["has_admin"]
            break
        except (OSError, http.client.HTTPException, json.JSONDecodeError):
            time.sleep(0.25)
    else:
        raise RuntimeError("legacy API readiness timeout")
    if not ready:
        call(
            port,
            "v1/tenant/super-admin/init",
            dict(**admin, confirm_password=admin["password"]),
        )
    token = call(port, "v1/login", admin)["token"]
    devices = []
    for i, acct in enumerate(d["accounts"]):
        if not call(
            port, "v1/user?email=" + acct["email"] + "&page=1&page_size=10", token=token
        )["total"]:
            call(
                port,
                "v1/user",
                dict(
                    **acct,
                    name="History tenant " + str(i),
                    phone_number="202555014" + str(i),
                ),
                token,
            )
        auth = call(port, "v1/login", acct)["token"]
        detail = call(port, "v1/user/detail", token=auth)
        t = detail["tenant_id"]
        assert detail["authority"] == "TENANT_ADMIN" and t != detail["id"]
        key = "history-" + t
        device = call(
            port,
            "v2/devices",
            dict(
                name=key,
                deviceKind="standalone",
                initialAdministrativeState="disabled",
                deviceParameters={},
            ),
            auth,
            key,
        )
        assert (
            device["administrativeState"] == "disabled"
            and device["activationState"] == "inactive"
            and not device.get("runtimeRef")
        )
        devices.append([device["id"], t])
    assert len(set(t for _, t in devices)) == 2
    d["devices"] = devices
    out.write_text(json.dumps(d))
    print("two tenant logins and disabled devices via original API", port)


def history(site, project, file):
    port, pg = connection(project, site)
    d = json.loads(file.read_bytes())
    require(
        (d["port"], d["pg"], d["project"]) == (port, pg, project), "unknown fixture"
    )
    require(
        len(d["devices"]) == 2
        and all(
            re.fullmatch("[0-9a-zA-Z-]{1,36}", v) for pair in d["devices"] for v in pair
        ),
        "invalid fixture",
    )
    require(
        sql(pg, "SELECT count(*) FROM public.telemetry_datas") == "0",
        "need a fresh test history",
    )
    now = time.time_ns() // 1000
    jobs = ["BEGIN;"]
    for device, tenant in d["devices"]:
        jobs.append(f"""INSERT INTO telemetry_datas(device_id,key,ts,string_v,tenant_id)
           SELECT '{device}','preexisting',{now}-n,repeat(md5(n::text),22),'{tenant}'
           FROM generate_series(1,50000) n;""")
    jobs.append(
        "SELECT count(*),sum(octet_length(string_v)) FROM telemetry_datas; COMMIT;"
    )
    print(sql(pg, "\n".join(jobs)))


def workload(site, project, file, loops):
    import psycopg

    port, pg = connection(project, site)
    d = json.loads(file.read_bytes())
    assert d["pg"] == pg and d["project"] == project and d["port"] == port
    hostport = int(
        json.loads(docker("inspect", project + "-entry"))[0]["HostConfig"][
            "PortBindings"
        ]["5432/tcp"][0]["HostPort"]
    )
    password = dict(
        x.split("=", 1) for x in (site / ".env").read_text().splitlines() if "=" in x
    )["TP_DATABASE_PASSWORD"]
    stream = "probe" + secrets.token_hex(5)
    now = time.time_ns() // 1000
    old = new = retries = 0
    conn = None
    start = time.monotonic()
    deadline = start + max(90, loops * 0.5 + 45)
    n = 0
    while n < loops and time.monotonic() < deadline:
        try:
            if conn is None:
                conn = psycopg.connect(
                    host="127.0.0.1",
                    port=hostport,
                    dbname="ThingsPanel",
                    user="postgres",
                    password=password,
                    connect_timeout=2,
                    sslmode="disable",
                    autocommit=True,
                )
                target = conn.execute(
                    "select exists(select 1 from pg_trigger where tgrelid='users'::regclass and tgname='tp_user_session_epoch')"
                ).fetchone()[0]
            with conn.transaction():
                for device, tenant in d["devices"]:
                    values = (device, stream, now + n, n, tenant)
                    for _ in range(2):
                        conn.execute(
                            "INSERT INTO telemetry_datas(device_id,key,ts,number_v,tenant_id) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                            values,
                        )
                    conn.execute(
                        "INSERT INTO telemetry_current_datas(device_id,key,ts,number_v,tenant_id) VALUES (%s,%s,to_timestamp(%s/1000000.0),%s,%s) ON CONFLICT (device_id,key) DO UPDATE SET ts=excluded.ts,number_v=excluded.number_v",
                        values,
                    )
                    if n >= 3:
                        conn.execute(
                            "UPDATE telemetry_datas SET number_v=%s WHERE device_id=%s AND key=%s AND ts=%s AND tenant_id=%s",
                            (n + 1000, device, stream, now + n - 3, tenant),
                        )
                    if n >= 7 and n % 5 == 0:
                        conn.execute(
                            "DELETE FROM telemetry_datas WHERE device_id=%s AND key=%s AND ts=%s AND tenant_id=%s",
                            (device, stream, now + n - 7, tenant),
                        )
                    if n % 10 == 0:
                        conn.execute(
                            """INSERT INTO alarm_history(id,alarm_config_id,group_id,scene_automation_id,name,content,alarm_status,tenant_id,create_at,alarm_device_list) VALUES(%s,'','','','isolated','test','N',%s,now(),'[]') ON CONFLICT DO NOTHING""",
                            (stream + tenant + str(n), tenant),
                        )
            if target:
                new += 1
            else:
                old += 1
            n += 1
            if n % 20 == 0:
                print("committed", n, "old", old, "new", new, flush=True)
            if new >= 8:
                break
            time.sleep(0.2)
        except psycopg.OperationalError:
            retries += 1
            if conn is not None:
                conn.close()
            conn = None
            time.sleep(0.1)
    require(n > 0 and conn is not None, "no writer available")
    expected = [
        (device, i, i + 1003 if i + 3 < n else i, tenant)
        for device, tenant in d["devices"]
        for i in range(n)
        if not (i >= 3 and (i + 7) % 5 == 0 and i + 7 < n)
    ]
    actual = conn.execute(
        "SELECT device_id,ts-%s,number_v,tenant_id FROM telemetry_datas WHERE key=%s",
        (now, stream),
    ).fetchall()
    require(sorted(expected) == sorted(actual), "inconsistent terminal history")
    require(
        conn.execute(
            "SELECT count(*) FROM alarm_history WHERE left(id,%s)=%s",
            (len(stream), stream),
        ).fetchone()[0]
        == 2 * ((n + 9) // 10),
        "alarm mismatch",
    )
    conn.close()
    print(
        json.dumps(
            dict(
                old=old,
                new=new,
                retries=retries,
                unique=len(actual),
                updated=max(0, n - 3) * 2,
                deleted=n * 2 - len(actual),
                alarms=2 * ((n + 9) // 10),
                verified=True,
            )
        ),
        flush=True,
    )


def device_write(file):
    d = json.loads(file.read_bytes())
    key = "later-" + secrets.token_hex(8)
    auth = call(d["port"], "v1/login", d["accounts"][0])["token"]
    body = dict(
        name=key,
        deviceKind="standalone",
        initialAdministrativeState="disabled",
        deviceParameters={},
    )
    one, two = [call(d["port"], "v2/devices", body, auth, key) for _ in range(2)]
    assert (
        one["id"] == two["id"]
        and one["activationState"] == "inactive"
        and not one.get("runtimeRef")
    )
    d.update(later=one["id"], key=key, old_token=auth)
    file.write_text(json.dumps(d))
    print("login, create and replay via original frontend passed")


def verify(file):
    d = json.loads(file.read_bytes())
    for i, a in enumerate(d["accounts"]):
        auth = call(d["port"], "v1/login", a)["token"]
        assert (
            call(d["port"], "v1/user/detail", token=auth)["tenant_id"]
            == d["devices"][i][1]
        )
        assert (
            call(d["port"], "v2/devices/" + d["devices"][i][0], token=auth)["id"]
            == d["devices"][i][0]
        )
        if i == 0:
            key = d["key"]
            assert (
                call(d["port"], "v2/devices/" + d["later"], token=auth)["id"]
                == d["later"]
            )
            assert (
                call(
                    d["port"],
                    "v2/devices",
                    dict(
                        name=key,
                        deviceKind="standalone",
                        initialAdministrativeState="disabled",
                        deviceParameters={},
                    ),
                    auth,
                    key,
                )["id"]
                == d["later"]
            )
        else:
            try:
                call(d["port"], "v2/devices/" + d["later"], token=auth)
            except RuntimeError as e:
                assert str(e).endswith(("403", "404"))
            else:
                raise RuntimeError("tenant escape")
    try:
        call(d["port"], "v1/user/detail", token=d["old_token"])
    except RuntimeError:
        pass
    else:
        raise RuntimeError("stale session")
    print(
        "new API old accounts, later device, idempotency, cross-tenant and stale token passed"
    )


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1] == "seed":
        seed(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    elif sys.argv[1] == "history":
        history(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    elif sys.argv[1] == "stream":
        workload(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]), int(sys.argv[5]))
    elif sys.argv[1] == "create":
        device_write(Path(sys.argv[2]))
    elif sys.argv[1] == "verify":
        verify(Path(sys.argv[2]))
