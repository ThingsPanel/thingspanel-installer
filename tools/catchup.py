"""Bounded PostgreSQL change reconciliation. Source snapshots stay read-only."""

import hashlib, re, subprocess as sp
from isolated import docker, require

HOST = "ThingsPanel"
META = "device_metadata"
TABLES = {
    META: {
        "devices": "id",
        "device_access_bindings": "tenant_id device_id",
        "metadata_idempotency": "tenant_id subject_id operation_name canonical_path idempotency_key",
        "metadata_audit_events": "id",
    },
    HOST: {
        "users": "id",
        "devices": "id",
        "operation_logs": "id",
        "alarm_history": "id",
        "alarm_info": "id",
        "telemetry_current_datas": "device_id key",
        "telemetry_datas": "device_id key ts",
    },
}
DYNAMIC = {
    "users": {
        "last_visit_time",
        "last_visit_ip",
        "last_visit_device",
        "updated_at",
        "password_fail_count",
    },
    "devices": {"is_online", "last_offline_time", "update_at", "updated_at"},
}
MAX = 64 * 1024 * 1024


def db(pg, sql, name=HOST):
    return docker(
        "exec",
        "-i",
        pg,
        "psql",
        "-U",
        "postgres",
        "-XqAt",
        "-v",
        "ON_ERROR_STOP=1",
        "-d",
        name,
        data=sql.encode(),
    )


def baseline_script():
    # Only known tables have a replay path. Everything else, including sequences, must stay equal.
    return (
        """set -eu
set -o pipefail
(
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
names='ThingsPanel automation device_metadata notification connector_runtime'
jobs=''
for name in $names;do
case "$name" in
"""
        + "".join(
            name
            + ') exclude="'
            + " ".join("--exclude-table-data=public." + n for n in tables)
            + '";;\n'
            for name, tables in TABLES.items()
        )
        + """
*) exclude='';;
esac
(
{
psql -XqAt -U postgres -d "$name" -v ON_ERROR_STOP=1 -c "SELECT datname FROM pg_database ORDER BY 1; SELECT nspname FROM pg_namespace WHERE nspname !~ '^pg_' ORDER BY 1" || exit 1
if test "$name" = ThingsPanel; then
psql -XqAt -U postgres -d "$name" -c "SELECT datname FROM pg_database ORDER BY 1" || exit 1
pg_dump -U postgres -d "$name" -n public -n thingsvis $exclude -T public.telemetry_datas || exit 1
pg_dump -U postgres -d "$name" -s -t public.telemetry_datas || exit 1
else
pg_dump -U postgres -d "$name" -n public -n thingsvis $exclude || exit 1
fi
} | sha256sum >"$dir/$name"
) &
jobs="$jobs $!"
done
for pid in $jobs;do wait "$pid";done
for name in $names;do cat "$dir/$name";done
)
"""
    )


def baseline(pg):
    checks = docker("exec", pg, "sh", "-ec", baseline_script()).splitlines()
    require(
        len(checks) == 5
        and all(re.fullmatch("[0-9a-f]{64}  -", line) for line in checks),
        "snapshot failed",
    )
    return checks


def catalog(pg):
    require(
        db(
            pg,
            "SELECT datname FROM pg_database WHERE NOT datistemplate ORDER BY 1",
            "postgres",
        ).splitlines()
        == sorted(
            ["postgres", HOST, META, "notification", "connector_runtime", "automation"]
        ),
        "unsupported database",
    )
    require(
        db(pg, "SELECT hypertable_name FROM timescaledb_information.hypertables")
        == "telemetry_datas",
        "unknown time series",
    )
    require(
        db(
            pg,
            "SELECT count(*) FROM pg_trigger WHERE tgrelid='users'::regclass AND tgname='tp_user_session_epoch'",
        )
        == "0",
        "unexpected session policy",
    )
    require(db(pg, "SELECT version_number FROM sys_version") == "25", "unknown schema")
    result = {}
    for name, tables in TABLES.items():
        desc = db(
            pg,
            "SELECT table_name,string_agg(column_name,',' ORDER BY ordinal_position) FROM information_schema.columns WHERE table_schema='public' GROUP BY 1",
            name,
        )
        cols = dict(row.split("|", 1) for row in desc.splitlines())
        result[name] = {}
        for table in tables:
            fields = cols[table].split(",")
            require(
                all(re.fullmatch("[a-z_][a-z_0-9]*", x) for x in fields),
                "unsupported columns",
            )
            result[name][table] = fields
    return result


def check_scope(pg):
    require(
        db(
            pg,
            "SELECT count(*) FROM (SELECT tenant_id FROM users WHERE authority='TENANT_ADMIN' GROUP BY tenant_id HAVING count(*)<>1 OR coalesce(tenant_id,'')='') t",
        )
        == "0",
        "ambiguous tenant",
    )
    require(
        db(pg, "SELECT count(*) FROM pg_prepared_xacts") == "0",
        "prepared transactions not supported",
    )
    for name in (
        HOST,
        META,
        "automation",
        "notification",
        "connector_runtime",
        "postgres",
    ):
        require(
            db(
                pg,
                """SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE relkind IN ('r','p','f','S','m','v') AND n.nspname NOT IN ('public','thingsvis','information_schema')
AND n.nspname !~ '^(pg_|_timescaledb_|timescaledb_)'""",
                name,
            )
            == "0",
            "unsupported application schema",
        )


def quoted(cols):
    return ",".join('"' + x + '"' for x in cols)


def assertion(expr):
    return "SELECT 1 / ((" + expr + ")::integer);\n"


def changes(name, table, columns):
    # All identifiers are checked at discovery. Preserve tenant associations on existing keys.
    key = TABLES[name][table].split()
    join = " AND ".join('a."' + x + '"=b."' + x + '"' for x in key)
    target = "public." + table
    limit = " JOIN dirty USING(device_id,key,ts)" if table == "telemetry_datas" else ""
    before = "incoming_" + table
    ids = quoted(key)
    fields = quoted(columns)
    sql = "CREATE UNIQUE INDEX ON " + before + " (" + ids + ");\n"
    sql += assertion(
        f"NOT EXISTS(SELECT 1 FROM {target} a JOIN {before} b ON {join} WHERE a.tenant_id IS DISTINCT FROM b.tenant_id)"
    )
    if table in (
        "telemetry_datas",
        "telemetry_current_datas",
        "alarm_history",
        "alarm_info",
    ):
        sql += assertion(
            f"NOT EXISTS(SELECT FROM {before} b WHERE NOT EXISTS(SELECT FROM public.users u WHERE u.tenant_id=b.tenant_id AND u.authority='TENANT_ADMIN'))"
        )
        if "alarm_device_list" in columns:
            sql += assertion(
                f"NOT EXISTS(SELECT FROM {before} b CROSS JOIN LATERAL jsonb_array_elements_text(b.alarm_device_list::jsonb) j(id) WHERE NOT EXISTS(SELECT FROM device_map m WHERE m.id=j.id AND m.tenant_id=b.tenant_id))"
            )
        if table.startswith("telemetry_"):
            sql += assertion(
                f"NOT EXISTS(SELECT FROM {before} b WHERE NOT EXISTS(SELECT FROM device_map m WHERE m.id=b.device_id AND m.tenant_id=b.tenant_id))"
            )
        subset = "EXISTS(SELECT FROM dirty b WHERE " + join + ") AND " if limit else ""
        sql += f"DELETE FROM {target} a WHERE {subset}NOT EXISTS(SELECT 1 FROM {before} b WHERE {join});\n"
    else:
        sql += assertion(
            f"NOT EXISTS(SELECT 1 FROM {target} a WHERE NOT EXISTS(SELECT 1 FROM {before} b WHERE {join}))"
        )
    if table == "users" or name == HOST and table == "devices":
        sql += assertion(
            f"NOT EXISTS(SELECT 1 FROM {before} b WHERE NOT EXISTS(SELECT 1 FROM {target} a WHERE {join}))"
        )
    elif name == META and table == "devices":
        sql += assertion(
            f"NOT EXISTS(SELECT FROM {before} b WHERE NOT EXISTS(SELECT FROM {target} a WHERE {join}) AND (b.administrative_state IS DISTINCT FROM 'disabled' OR b.activation_state IS DISTINCT FROM 'inactive'))"
        )
    mutable = [
        c
        for c in columns
        if c not in key
        and c != "tenant_id"
        and c
        in DYNAMIC.get(
            table, columns if table.startswith(("alarm_", "telemetry_")) else ()
        )
    ]
    if mutable:
        assignments = ",".join('"' + c + '"=b."' + c + '"' for c in mutable)
        diff = " OR ".join(
            'a."' + c + '"::text IS DISTINCT FROM b."' + c + '"::text' for c in mutable
        )
        sql += f"UPDATE {target} a SET {assignments} FROM {before} b WHERE {join} AND ({diff});\n"
    sql += f"INSERT INTO {target} ({fields}) SELECT {fields} FROM {before} b WHERE NOT EXISTS(SELECT 1 FROM {target} a WHERE {join});\n"
    if table == "users":
        # session_epoch.sql advances all existing users exactly once on this source.
        fields = fields.replace('"auth_version"', '"auth_version"-1 AS "auth_version"')
    # Verify every copied field, including opaque credential columns, before committing.
    sql += assertion(
        f"NOT EXISTS(SELECT 1 FROM (SELECT {fields} FROM {target}{limit}) a FULL JOIN {before} b ON {join} WHERE row_to_json(a)::text IS DISTINCT FROM row_to_json(b)::text)"
    )
    return sql


TRACK = """
BEGIN;
SET LOCAL lock_timeout='2s';
CREATE SCHEMA transfer_keys;
REVOKE ALL ON SCHEMA transfer_keys FROM PUBLIC;
CREATE TABLE transfer_keys.dirty(device_id varchar(36),key varchar(255),ts bigint,PRIMARY KEY(device_id,key,ts));
CREATE FUNCTION transfer_keys.track() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $f$
BEGIN
 IF TG_OP <> 'INSERT' THEN
   INSERT INTO transfer_keys.dirty VALUES(OLD.device_id,OLD.key,OLD.ts) ON CONFLICT DO NOTHING;
 END IF;
 IF TG_OP <> 'DELETE' THEN
   INSERT INTO transfer_keys.dirty VALUES(NEW.device_id,NEW.key,NEW.ts) ON CONFLICT DO NOTHING;
 END IF;
 RETURN NULL;
END $f$;
REVOKE ALL ON FUNCTION transfer_keys.track() FROM PUBLIC;
CREATE TRIGGER tp_transfer_mark AFTER INSERT OR UPDATE OR DELETE ON public.telemetry_datas FOR EACH ROW EXECUTE FUNCTION transfer_keys.track();
COMMIT;
"""
UNTRACK = """
BEGIN;
SET LOCAL lock_timeout='2s';
DROP TRIGGER tp_transfer_mark ON public.telemetry_datas;
DROP FUNCTION transfer_keys.track();
DROP TABLE transfer_keys.dirty;
DROP SCHEMA transfer_keys;
COMMIT;
"""


def watched(pg):
    return (
        db(
            pg,
            "SELECT count(*) FROM pg_trigger WHERE tgrelid='public.telemetry_datas'::regclass AND tgname='tp_transfer_mark' AND tgenabled='O'",
        )
        == "1"
    )


def canonical(raw):
    import uuid

    try:
        return str(uuid.UUID(raw))
    except ValueError:
        return str(
            uuid.uuid5(uuid.NAMESPACE_OID, "thingspanel/community/tenant/" + raw)
        )


def valid_tenants(pg):
    tenants = {}
    raw = db(
        pg, "SELECT tenant_id FROM users WHERE authority='TENANT_ADMIN' ORDER BY 1"
    )
    for t in raw.splitlines():
        require(
            re.fullmatch("[0-9a-zA-Z-]{1,36}", t) and canonical(t) not in tenants,
            "ambiguous owner",
        )
        tenants[canonical(t)] = t
    return tenants


def psql(pg, name):
    return [
        "docker",
        "exec",
        "-i",
        pg,
        "psql",
        "-U",
        "postgres",
        "-XqAt",
        "-v",
        "ON_ERROR_STOP=1",
        "-d",
        name,
    ]


def stream(cmd, query):
    with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL) as p:
        p.stdin.write(query.encode())
        p.stdin.close()
        data = p.stdout.read(MAX + 1)
        if len(data) > MAX:
            p.kill()
            raise RuntimeError("delta exceeds staging budget")
        require(p.wait() == 0, "source read failed")
        return data


def block(table, columns, data):
    return f"COPY {table} ({columns}) FROM STDIN;\n".encode() + data + b"\\.\n"


def apply(old, new, name, fields, owners, mapping):
    # COPY output escapes tabs, backslashes and line breaks. No incoming value becomes SQL.
    selects = []
    for table, cols in fields.items():
        tail = (
            " JOIN transfer_keys.dirty USING(device_id,key,ts)"
            if table == "telemetry_datas"
            else ""
        )
        selects.append(
            f"COPY (SELECT {quoted(cols)} FROM public.{table}{tail}) TO STDOUT;"
        )
    if name == HOST:
        selects.append("COPY transfer_keys.dirty TO STDOUT;")
    raw = stream(
        psql(old, name),
        "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n"
        + "\n\\echo __NEXT__\n".join(selects)
        + "\nCOMMIT;\n",
    )
    batches = raw.split(b"__NEXT__\n")
    require(len(batches) == len(selects), "incomplete input")
    buffer = bytearray(
        b"BEGIN; SET LOCAL lock_timeout='2s'; SET LOCAL statement_timeout='20s';\n"
    )
    if name == HOST:
        buffer.extend(
            b"CREATE TEMP TABLE device_map(id text PRIMARY KEY,tenant_id text);\n"
        )
        buffer.extend(block("device_map", "id,tenant_id", mapping))
        buffer.extend(
            b"INSERT INTO device_map SELECT id,tenant_id FROM public.devices ON CONFLICT DO NOTHING;\n"
        )
        buffer.extend(
            assertion(
                "NOT EXISTS(SELECT FROM public.devices d JOIN device_map m ON m.id=d.id WHERE m.tenant_id IS DISTINCT FROM d.tenant_id)"
            ).encode()
        )
        buffer.extend(
            b"CREATE TEMP TABLE dirty(device_id text,key text,ts bigint,PRIMARY KEY(device_id,key,ts));\n"
        )
        buffer.extend(block("dirty", "device_id,key,ts", batches[-1]))
    for (table, cols), data in zip(fields.items(), batches):
        keys = quoted(cols)
        buffer.extend(
            f"CREATE TEMP TABLE incoming_{table} AS SELECT {keys} FROM public.{table} WITH NO DATA;\n".encode()
        )
        buffer.extend(block("incoming_" + table, keys, data))
        buffer.extend(changes(name, table, cols).encode())
    buffer.extend(b"COMMIT;\n")
    proc = sp.run(psql(new, name), input=buffer, capture_output=True)
    if proc.returncode:
        # Never emit SQL error details: values may contain private material.
        msg = proc.stderr.decode(errors="replace")
        code = next(
            (
                x
                for x in (
                    "division by zero",
                    "duplicate key",
                    "violates foreign key",
                    "does not exist",
                    "cannot insert",
                    "syntax error",
                    "invalid input",
                    "ambiguous",
                    "permission denied",
                )
                if x in msg
            ),
            "query failed",
        )
        raise RuntimeError(
            "blocked "
            + name
            + " "
            + code
            + " "
            + hashlib.sha256(proc.stderr).hexdigest()[:10]
        )
    return (
        [len(batches[-1].splitlines()), len(batches[-2].splitlines())]
        if name == HOST
        else len(batches[0].splitlines())
    )


def sync(old, new, fields, owners):
    devices = apply(old, new, META, fields[META], owners, b"")
    rows = stream(
        psql(new, META),
        "COPY (SELECT id,tenant_id FROM devices ORDER BY id) TO STDOUT;\n",
    )
    mapping = bytearray()
    for line in rows.splitlines():
        device, native = line.decode().split("\t")
        require(native in owners, "unmapped device tenant")
        mapping.extend((device + "\t" + owners[native] + "\n").encode())
    touched, live = apply(old, new, HOST, fields[HOST], owners, mapping)
    return dict(
        devices=devices,
        changed_keys=touched,
        current_keys=live,
        tombstones=touched - live,
    )


# record_send includes field types, lengths, NULL markers and all values.
# Send one fixed-width digest per row, in stable key order, for the final SHA-256.
HISTORY = """set -eu
set -o pipefail
psql -U postgres -d ThingsPanel -XqAt -v ON_ERROR_STOP=1 -c 'SELECT count(*) FROM public.telemetry_datas'
psql -U postgres -d ThingsPanel -XqAt -v ON_ERROR_STOP=1 -c 'COPY (SELECT sha256(record_send(t)) FROM public.telemetry_datas t ORDER BY device_id COLLATE "C",key COLLATE "C",ts) TO STDOUT WITH (FORMAT binary)' | sha256sum
"""


def history(pg):
    n, h = docker("exec", pg, "sh", "-ec", HISTORY).splitlines()
    require(
        n.isdigit() and re.fullmatch("[0-9a-f]{64}  -", h), "invalid telemetry receipt"
    )
    return (int(n), h[:64])
