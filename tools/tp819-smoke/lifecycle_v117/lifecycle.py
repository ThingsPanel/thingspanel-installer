"""Test-only; run exclusively on an isolated hosted Linux runner via reviewed stock harness."""
from lab_api import api,init,read_private
import json,os,pathlib,re,subprocess,sys,time

project=os.environ['TP819_PROJECT']
root=pathlib.Path.cwd().resolve()
assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_OS')=='Linux'
assert os.environ.get('RUNNER_ARCH')=='X64' and os.getuid()==0
assert os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_REPOSITORY')=='ThingsPanel/thingspanel-installer'
assert re.fullmatch(r'tp819-ci-[0-9]+-[0-9]+',project)
assert root==pathlib.Path(os.environ['RUNNER_TEMP'])/project/'stack'==pathlib.Path(os.environ['TP819_LAB_DIR'])
image='sha256:2b75c4aa415e31dfc14585462644666034d27091ab042887e60f13d542bf55c7'
agent='tp-agent-'+project
sim=project+'-simulator'
helper=os.environ['TP819_OFFICIAL_SMOKE_HELPER']

def cmd(*args):
    return subprocess.check_output(args,stderr=subprocess.DEVNULL,text=True,timeout=60)
def inspection(name):
    v=json.loads(cmd('docker','inspect',name))
    assert len(v)==1
    return v[0]
def scope_sim():
    x=inspection(sim)
    assert x['Name']=='/'+sim and x['State']['Running']
    assert set(x['NetworkSettings']['Networks'])=={project+'_thingspanel_network'}
    assert x['NetworkSettings']['Networks'][project+'_thingspanel_network']['IPAddress']=='172.31.219.240'
def count():
    scope_sim()
    x=json.loads(cmd('docker','exec',sim,'wget','-qO-','http://127.0.0.1:8080/count'))
    assert type(x['requests']) is int and x['requests']>=0
    return x['requests']
def ledger():
    v=json.loads(cmd('docker','exec',agent,'cat','/run/agent/state/state.json.activation'))
    return v['instances']['http-poll']
def token_and_cid(r):
    cid=r['container_id']
    assert re.fullmatch('[0-9a-f]{64}',cid)
    x=inspection(cid)
    assert x['Id']==cid and x['Image']==image and x['State']['Running']
    assert set(x['NetworkSettings']['Networks'])=={project+'_thingspanel_network'}
    env=dict(v.split('=',1) for v in x['Config']['Env'] if '=' in v)
    tok=env['TP_PLUGIN_RUNTIME_TOKEN']
    assert tok and '\n' not in tok
    return tok,cid
def runtime_access(token):
    # Actual stock CE POST with SDK Bearer. Never use headerless legacy compatibility.
    return api('POST','/api/v1/plugin/service/access/list',base='http://127.0.0.1:58145',
               body={'service_identifier':'http-poll'},headers={'Authorization':'Bearer '+token})
def denied(token):
    try: runtime_access(token)
    except RuntimeError as e:
        return 'HTTP 503' in str(e)
    return False
def wait(label,func,timeout=180):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            r=func()
            if r:
                print('PASS '+label,flush=True)
                return r
        except (RuntimeError,TimeoutError,subprocess.SubprocessError):
            pass
        time.sleep(3)
    raise RuntimeError('gate timeout: '+label)
def stopped(cid,generation):
    r=ledger()
    if r.get('generation')!=generation or not r.get('revoked') or r.get('started') or r.get('stop_intent'):return False
    # Fail closed on ambiguous Docker lookup: use complete list of running IDs instead of assuming inspect miss.
    return cid not in cmd('docker','ps','--no-trunc','--format','{{.ID}}').splitlines()
def agent_restart():
    x=inspection(agent)
    assert x['Name']=='/'+agent and x['State']['Running']
    state=[m for m in x['Mounts'] if m['Destination']=='/run/agent/state']
    assert len(state)==1 and state[0]['Type']=='bind' and pathlib.Path(state[0]['Source']).is_relative_to(root)
    cid=x['Id'];assert re.fullmatch('[0-9a-f]{64}',cid)
    started_at=x['State']['StartedAt']
    cmd('docker','restart','--time','15',cid)
    new=inspection(cid)
    assert new['Id']==cid and new['State']['StartedAt']!=started_at and new['State']['Running']
    wait('same isolated Agent restarted with existing state',lambda: subprocess.run(['docker','exec',cid,'test','-S','/run/agent-ctl/agent.sock'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0,30)

def main():
    scope_sim()
    admin,tenant=init()
    catalog=api('GET','/api/v1/plugin/catalog',admin)
    e=[x for x in catalog if x['id']=='http-poll']; assert len(e)==1 and e[0]['version']=='1.1.1' and not e[0].get('installation')
    subprocess.run(['python3',helper,'clean'],check=True)
    row=api('POST','/api/v1/plugin/installs',admin,{'plugin_id':'http-poll','config':{'HTTP_POLL_ALLOWED_CIDRS':'172.31.219.240/32'}},headers={'Idempotency-Key':'tp819-lab-p001-v117-lifecycle'})
    iid=row['id'];assert re.fullmatch(r'[0-9a-f-]{36}',iid)
    path='/api/v1/plugin/installs/'+iid
    def get(): return api('GET',path,admin)
    def enabled(g=None):
        v=get()
        return v if v['state']=='enabled' and v['desired']=='enabled' and v['health']=='ok' and v['version']=='1.1.1' and (g is None or v['generation']>g) else None
    before=wait('stock install enabled exact 1.1.1',enabled)
    subprocess.run(['python3',helper,'running'],check=True)
    # Actual prior successful T001 bind source narrowed by prepare.py to one synthetic profile.
    subprocess.run([sys.executable,sys.argv[1]],check=True,stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable,'tools/scope_sync.py','once','--stack-dir',str(root)],check=True,stdout=subprocess.DEVNULL)
    info=read_private('p001-bound-ids.json');assert set(info)=={'T001'}
    i=info['T001']; device=i['device_id']
    r=ledger();g=before['generation'];assert g>0 and r['generation']==g and r['started'] and not r['revoked']
    tok,oldcid=token_and_cid(r)
    def current():
        got=api('GET','/api/v1/telemetry/datas/current/'+device,tenant)
        rows=[q for q in got if q.get('device_id')==device and q.get('key')=='pv1_power' and type(q.get('value')) in (int,float) and q.get('ts') is not None]
        return rows[0] if len(rows)==1 else None
    def history(sample):
        now=int(time.time())
        rows=api('GET','/api/v1/telemetry/datas/history',tenant,query={'device_id':device,'key':'pv1_power','start_time':now-600,'end_time':now+2})
        return any(q.get('device_id')==device and q.get('key')=='pv1_power' and q.get('value')==sample['value'] and q.get('ts') is not None for q in rows)
    def newest(after=120):
        v=current()
        return v if v and v['value']>after and v['value']<=120+count() and history(v) else None
    base=wait('bound owner current and history from counted synthetic GET',newest)
    wait('existing binding visible under live runtime credential',lambda: any(x.get('id')==i['access_id'] for x in runtime_access(tok)))
    # Only the dedicated fixture's normally authenticated administrator invokes the state transitions.
    api('POST',path+'/disable',admin)
    def disabled():
        x=get()
        return x['state']=='installed' and x['desired']=='disabled' and x['generation']==g and x['version']=='1.1.1' and x['config'].get('HTTP_POLL_ALLOWED_CIDRS')=='172.31.219.240/32'
    wait('normal admin disable reached configured stopped state',disabled)
    wait('old generation revoked and exact Docker target stopped',lambda: stopped(oldcid,g))
    wait('old runtime bearer rejected by actual stock access-list',lambda:denied(tok))
    n=count(); frozen=current();assert frozen and frozen['value']>=base['value']
    assert history(frozen)
    # A complete 35s quiet interval >3 polling periods, with actual user data and wire counters checked.
    def history_snapshot():
        now=int(time.time())
        rows=api('GET','/api/v1/telemetry/datas/history',tenant,query={'device_id':device,'key':'pv1_power','start_time':now-600,'end_time':now+2})
        return sorted((str(q['ts']),q['value']) for q in rows if q.get('device_id')==device and q.get('key')=='pv1_power' and q.get('ts') is not None)
    history_before=history_snapshot()
    assert history_before
    def quiet():
        stop=time.monotonic()+35
        while time.monotonic()<stop:
            assert count()==n and current()==frozen and history_snapshot()==history_before and disabled() and stopped(oldcid,g) and denied(tok)
            time.sleep(5)
    quiet(); print('PASS disabled old generation quiet request counter and unchanged owner data',flush=True)
    agent_restart()
    quiet();print('PASS disabled state and old bearer denial persist across Agent restart',flush=True)
    api('POST',path+'/enable',admin)
    again=wait('normal admin re-enable reached newer generation',lambda:enabled(g))
    rr=ledger();assert rr['generation']==again['generation'] and rr['started'] and not rr['revoked']
    nexttok,newcid=token_and_cid(rr);assert nexttok!=tok and newcid!=oldcid
    subprocess.run(['python3',helper,'running'],check=True)
    wait('old runtime bearer remains denied and new bearer sees same binding',lambda:denied(tok) and any(x.get('id')==i['access_id'] for x in runtime_access(nexttok)))
    wait('same original owner device receives newer current and history',lambda: newest(frozen['value']))
    assert count()>n
    assert history(frozen)
    print('PASS exact retained signed 1.1.1 synthetic disable/restart/re-enable lifecycle',flush=True)

if __name__=='__main__': main()
