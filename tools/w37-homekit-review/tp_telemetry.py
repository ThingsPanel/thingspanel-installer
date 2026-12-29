"""Stock v1.4.9 single-device telemetry response mapping, no platform credential.
A trusted operator-scoped source must provide raw exact rows for the configured
tenant & device. No platform routes, network or command authority here.
"""
import datetime,math,time
from dataclasses import dataclass
from bridge import valid

@dataclass(frozen=True)
class Point:
    remote_key:str
    field:str
    unit:str|None=None

def timestamp(value):
    # PostgreSQL timestamptz Go JSON time.Time uses RFC3339, with explicit offset.
    # No ambiguous local time, numeric epochs or missing timestamps.
    if not isinstance(value,str) or len(value)>40:raise ValueError("timestamp required")
    dt=datetime.datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None or dt.utcoffset() is None:raise ValueError("timestamp zone required")
    ts=dt.timestamp()
    if not math.isfinite(ts):raise ValueError("invalid timestamp")
    return ts

def mapped_snapshot(rows,*,binding,points,prior=None,now=None):
    if type(rows) is not list or not 1<=len(rows)<=1024 or len({p.remote_key for p in points})!=len(points) or len({p.field for p in points})!=len(points):raise ValueError("invalid mapping")
    now=time.time() if now is None else now
    requested={p.remote_key:p for p in points}
    fields={}
    times={}
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or row.get("tenant_id")!=binding.tenant or row.get("device_id")!=binding.device:
            raise PermissionError("unexpected access scope")
        key=row.get("key")
        if key not in requested:continue
        if key in seen:raise ValueError("duplicate telemetry key")
        seen.add(key);p=requested[key]
        # Require explicitly configured physical unit (for fixture payloads that
        # provide unit metadata); no conversion guess for temperature/percent.
        if p.unit is not None and row.get("unit")!=p.unit:raise ValueError("wrong unit")
        val=row.get("value");t=timestamp(row.get("ts"))
        if not valid(p.field,val) or not 0<=now-t<=30:raise ValueError("stale/invalid field")
        fields[p.field]=val;times[p.field]=t
    if seen!=set(requested):raise ValueError("missing field")
    if prior is not None:
        if set(prior)!=set(times) or any(times[k]<prior[k] for k in times):raise ValueError("out of order")
    return fields,times

def independent_readback(rows,*,binding,points,previous_times,field,wanted,issued_at,now=None):
    fields,times=mapped_snapshot(rows,binding=binding,points=points,prior=previous_times,now=now)
    # Stock response contains actual observation timestamp, not receive time.
    # A previously cached equal value cannot acknowledge a new command.
    if field not in fields or fields[field]!=wanted or times[field]<=max(previous_times[field],issued_at):raise ValueError("no new matching observation")
    return fields,times
