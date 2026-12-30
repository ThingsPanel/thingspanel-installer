#!/usr/bin/env python3
"""Read isolated native tenant state; no database or direct telemetry injection."""
from lab_api import *
from fixture import KINDS, EXPECTED, parse_ts, phase_write
import math,subprocess
_,tenant=init()
state=read_private('p077-bound.json')
profiles=state['profiles']
assert set(profiles)==set(KINDS)
anchor=state['anchor']

def wait(kind,label,fn,seconds=150):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        try:
            item=fn()
            if item:
                print('PASS',kind,label,flush=True)
                return item
        except (RuntimeError,TimeoutError,urllib.error.URLError,TypeError,ValueError,KeyError):
            pass
        time.sleep(3)
    print('FAIL',kind,label,flush=True)
    raise RuntimeError('failed acceptance gate')

def equal(actual,expected):
    if isinstance(expected,(str,bool)):return actual==expected
    return isinstance(actual,(int,float)) and not isinstance(actual,bool) and math.isclose(actual,expected,rel_tol=0,abs_tol=1e-8)
def discovered(info,bound):
    r=api('GET','/api/v1/service/access/device/list',tenant,query={'voucher':info['voucher'],'page':1,'page_size':10})
    return any(x.get('device_number')==info['device_number'] and x.get('is_bind',False) is bound for x in r.get('list',[]))
def current(kind,info,phase,prev=None):
    did=info['device_id']
    got=api('GET','/api/v1/telemetry/datas/current/'+did,tenant)
    if not isinstance(got,list):return None
    rows={r['key']:r for r in got if r.get('device_id')==did and r.get('ts') is not None}
    expected=EXPECTED[kind][phase]
    if not all(equal(rows[k]['value'],v) for k,v in expected.items()):return None
    # Every expected field must be fresh; one endpoint failing must not
    # yield mixed previous/new phase values.
    times=[parse_ts(rows[k]['ts']) for k in expected]
    if any(abs(time.time()-ts)>90 for ts in times) or (prev and min(times)<=prev['ts']):return None
    return {'ts':min(times)}
def online(info):
    row=api('GET','/api/v1/device/online/status/'+info['device_id'],tenant)
    return row.get('is_online')==1 and row.get('device_status')==1
def history(kind,info):
    did=info['device_id']
    # Check both changing measurement keys, zero power must persist.
    keys=('active_power','meter_energy','current_l1')
    for k in keys:
        rows=api('GET','/api/v1/telemetry/datas/history',tenant,query={'device_id':did,'key':k,'start_time':anchor-120,'end_time':int(time.time())+1})
        if not isinstance(rows,list):return False
        e=EXPECTED[kind]
        good=[r for r in rows if r.get('device_id')==did and r.get('key')==k and r.get('ts') is not None]
        old=[parse_ts(r['ts']) for r in good if equal(r.get('value'),e['baseline'][k])]
        new=[parse_ts(r['ts']) for r in good if equal(r.get('value'),e['recovery'][k])]
        if not old or not new or min(old)>=max(new):return False
    return True

for kind in KINDS:wait(kind,'bound device discovery',lambda:discovered(profiles[kind],True))
baseline={kind:wait(kind,'baseline current values',lambda:current(kind,profiles[kind],'baseline')) for kind in KINDS}
phase_write('stale')
def counter():
    sim=os.environ['TP819_PROJECT']+'-simulator'
    return json.loads(subprocess.check_output(['docker','exec',sim,'wget','-qO-','http://127.0.0.1:18083/stale-count'],timeout=10))
# Confirm each connector-facing port really served at least two stale replies.
for kind in KINDS:
    wait(kind,'two stale fixture replies observed',lambda:counter()[kind]>=2,100)
# Wait another poll interval before reading unchanged data (not merely a race).
time.sleep(17)
sentinels={'active_power':9999,'meter_energy':99.999,'current_l1':9.999}
def no_stale(kind,info):
    did=info['device_id']
    got=api('GET','/api/v1/telemetry/datas/current/'+did,tenant)
    rows={r['key']:r for r in got if r.get('device_id')==did and r.get('ts') is not None}
    if not all(equal(rows[k]['value'],v) for k,v in EXPECTED[kind]['baseline'].items()):return False
    for k,v in sentinels.items():
        rows=api('GET','/api/v1/telemetry/datas/history',tenant,query={'device_id':did,'key':k,'start_time':anchor-900,'end_time':int(time.time())+1})
        if not isinstance(rows,list) or any(r.get('device_id')==did and r.get('key')==k and equal(r.get('value'),v) for r in rows):return False
    return True
for kind in KINDS:
    assert no_stale(kind,profiles[kind]), 'stale value reached current/history or baseline lost'
    print('PASS',kind,'stale replies not written to current or history',flush=True)
phase_write('recovery')
for kind in KINDS:
    wait(kind,'recovery current values',lambda:current(kind,profiles[kind],'recovery',baseline[kind]))
    wait(kind,'history baseline and recovery',lambda:history(kind,profiles[kind]))
    wait(kind,'online state',lambda:online(profiles[kind]))
for kind in KINDS:
    api('DELETE','/api/v1/device/'+profiles[kind]['device_id'],tenant)
    wait(kind,'unbound device discovery',lambda:discovered(profiles[kind],False),100)
