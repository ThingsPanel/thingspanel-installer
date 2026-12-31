"""Hosted Linux only; assert actual tenant API, not fixture-only observations."""
from lab_api import api,init,read_private
from math import isclose
import os,pathlib,re,subprocess,sys,time,urllib.error,json
root=pathlib.Path.cwd().resolve()
project=os.environ['TP819_PROJECT']
assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_OS')=='Linux' and os.environ.get('RUNNER_ARCH')=='X64' and os.getuid()==0
assert os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_REPOSITORY')=='ThingsPanel/thingspanel-installer'
assert re.fullmatch(r'tp819-ci-[0-9]+-[0-9]+',project)
assert root==pathlib.Path(os.environ['RUNNER_TEMP'])/project/'stack'==pathlib.Path(os.environ['TP819_LAB_DIR'])
fixture=root.parent/'private'/'p050-fixture'
helper=os.environ['TP819_OFFICIAL_SMOKE_HELPER']
sim=project+'-simulator'
def wait(label,fn,seconds=180):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        try:
            if fn():
                print('PASS '+label,flush=True);return
        except (RuntimeError,TimeoutError,urllib.error.URLError,subprocess.SubprocessError):pass
        time.sleep(3)
    raise RuntimeError('gate timeout '+label)
def equal(a,b):return type(a) in (int,float) and isclose(a,b,rel_tol=0,abs_tol=1e-8)
def phase_count(phase):
    p=subprocess.run(['docker','logs',sim],capture_output=True,text=True,check=True,timeout=15)
    return sum(l.endswith('P050_PHASE '+phase) for l in (p.stdout+'\n'+p.stderr).splitlines())
def device_rows(access_id,tenant):
    # /device/list is an unbound-gateway selector, not the paginated tenant
    # device query. The latter filters on exact service_access_id.
    row=api('GET','/api/v1/device',tenant,query={'service_access_id':access_id,'page':1,'page_size':10})
    assert isinstance(row,dict) and type(row.get('total')) is int and isinstance(row.get('list'),list)
    assert row['total']>=0 and len(row['list'])==min(row['total'],10)
    return row['total'],row['list']

def tenant_identity(tenant):
    # Exact stock legacy tenant IDs are eight hex digits, while the user
    # ID is a UUID. Use the authenticated server endpoints, not JWT parsing.
    tid=api('GET','/api/v1/user/tenant/id',tenant)
    detail=api('GET','/api/v1/user/detail',tenant)
    assert isinstance(tid,str) and re.fullmatch(r'[0-9a-f]{8}',tid)
    assert isinstance(detail,dict) and detail.get('tenant_id')==tid
    assert detail.get('authority')=='TENANT_ADMIN' and detail.get('status')=='N'
    assert detail.get('email')=='tp819-lab-tenant@example.invalid'
    uid=detail.get('id')
    assert isinstance(uid,str) and re.fullmatch(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}',uid)
    return tid,uid

def verify_persisted_probe(rows,tid,plugin_id,owner_id,owner_voucher,probe_id,probe_voucher):
    assert owner_id!=probe_id and owner_voucher!=probe_voucher
    owner=[a for a in rows if a.get('id')==owner_id]
    hits=[a for a in rows if a.get('id')==probe_id]
    # Require both exact vouchers and plugin IDs to belong to the
    # authenticated owner tenant, rather than trusting format or equality alone.
    for found,voucher in ((owner,owner_voucher),(hits,probe_voucher)):
        assert len(found)==1 and found[0].get('voucher')==voucher
        assert found[0].get('service_plugin_id')==plugin_id and found[0].get('tenant_id')==tid

def phase_set(phase):
    assert phase in ('baseline','required-null','not-installed','http503','recovery')
    tmp=fixture/'phase.tmp';tmp.write_text(phase+'\n');tmp.chmod(0o444);tmp.replace(fixture/'phase')
def main():
    x=json.loads(subprocess.check_output(['docker','inspect',sim],timeout=30))[0]
    assert x['Name']=='/'+sim and x['State']['Running'] and set(x['NetworkSettings']['Networks'])=={project+'_thingspanel_network'}
    assert x['NetworkSettings']['Networks'][project+'_thingspanel_network']['IPAddress']=='172.31.219.240'
    assert x['Config']['User']=='65534:65534' and x['HostConfig']['ReadonlyRootfs']
    assert x['HostConfig']['PortBindings'] in (None,{})
    admin,tenant=init()
    owner_identity=tenant_identity(tenant)
    catalog=api('GET','/api/v1/plugin/catalog',admin)
    e=[x for x in catalog if x['id']=='http-poll'];assert len(e)==1 and e[0]['version']=='1.1.1' and not e[0].get('installation')
    subprocess.run(['python3',helper,'clean'],check=True)
    row=api('POST','/api/v1/plugin/installs',admin,{'plugin_id':'http-poll','config':{'HTTP_POLL_ALLOWED_CIDRS':'172.31.219.240/32'}},headers={'Idempotency-Key':'tp819-lab-p050-v117'})
    iid=row['id'];assert re.fullmatch(r'[0-9a-f-]{36}',iid)
    def enabled():
        v=api('GET','/api/v1/plugin/installs/'+iid,admin)
        return v['state']=='enabled' and v['desired']=='enabled' and v['health']=='ok' and v['version']=='1.1.1'
    wait('stock install enabled exact 1.1.1',enabled)
    subprocess.run(['python3',helper,'running'],check=True)
    subprocess.run([sys.executable,sys.argv[1]],check=True,stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable,'tools/scope_sync.py','once','--stack-dir',str(root)],check=True,stdout=subprocess.DEVNULL)
    state=read_private('p001-bound-ids.json');assert set(state)=={'P050'}
    info=state['P050'];device=info['device_id']
    base=info['expected'];assert len(base)==4
    keys=set(base);start=int(time.time())-600
    def discovery(voucher=None):
        return api('GET','/api/v1/service/access/device/list',tenant,query={'voucher':info['voucher'] if voucher is None else voucher,'page':1,'page_size':10})
    def discovered(bound):
        return any(r.get('device_number')==info['device_number'] and r.get('is_bind',False)==bound for r in discovery()['list'])
    def current():
        rows=api('GET','/api/v1/telemetry/datas/current/'+device,tenant)
        fields={r['key']:r for r in rows if r.get('device_id')==device and r.get('ts') is not None}
        return {k:fields[k] for k in keys if k in fields}
    def values(w):
        got=current()
        return set(got)==keys and all(equal(got[k]['value'],v) for k,v in w.items())
    def history():
        now=int(time.time())
        return {k:[q for q in api('GET','/api/v1/telemetry/datas/history',tenant,query={'device_id':device,'key':k,'start_time':start,'end_time':now+2}) if q.get('device_id')==device and q.get('key')==k and q.get('ts') is not None] for k in keys}
    def historical(w):
        h=history()
        return all(any(equal(q['value'],v) for q in h[k]) for k,v in w.items())
    def online():
        v=api('GET','/api/v1/device/online/status/'+device,tenant)
        return v.get('is_online')==1 and v.get('device_status')==1
    wait('P050 bound discovery',lambda:discovered(True))
    wait('P050 four current fields',lambda:values(base))
    wait('P050 four historical fields',lambda:historical(base))
    wait('P050 online',online)
    def hist_snapshot():
        return {k:sorted((str(q['ts']),q['value']) for q in hist) for k,hist in history().items()}
    for phase,poison in [('required-null',[808,708,308]),('not-installed',[809,709,309,89]),('http503',[])]:
        phase_set(phase)
        # wait for periodic plugin polls BEFORE invoking discovery, so discovery cannot fake evidence of collection.
        wait('private fixture '+phase+' first poll',lambda:phase_count(phase)>=1,90)
        time.sleep(12);assert values(base)
        frozen=current();before=hist_snapshot()
        n=phase_count(phase)
        wait('private fixture '+phase+' later poll',lambda:phase_count(phase)>n,90)
        time.sleep(12)
        assert current()==frozen and hist_snapshot()==before
        assert not any(equal(v,p) for hist in before.values() for _,v in hist for p in poison)
        print('PASS P050 '+phase+' polled rejected',flush=True)
        if phase=='not-installed':
            # ListDevices shares groupKey/stateFor/samplesDue with periodic
            # collection; valid cached rejection need not issue a new GET.
            def denied(voucher=None):
                try:
                    got=discovery(voucher)
                except RuntimeError as exc:
                    # Exact CE connector-forwarding error; don't treat a
                    # DB/access-lookup failure, auth failure or unrelated 5xx
                    # as a valid plugin rejection.
                    if re.fullmatch(r'GET /api/v1/service/access/device/list: (returned code 105001|HTTP [1-5][0-9]{2}, code 105001)',str(exc)):
                        return True
                    raise
                return isinstance(got,dict) and got.get('list')==[]
            if not denied():
                print('FAIL_GATE P050 existing discovery admitted not-installed',flush=True)
                raise RuntimeError('existing key discovery admitted not-installed')
            print('PASS P050 existing not-installed discovery rejected',flush=True)
            fresh=json.loads(info['voucher'])
            cfg=json.loads(fresh['poll_config'])
            assert cfg['static_device_id']=='owner-asset-alias' and cfg['success_path']=='/IsSystemInstalled' and cfg['success_value_integer']==1
            # A unique unbound alias changes only the poll-cache key, not
            # endpoint/guard/fields. Never bind this probe.
            cfg['static_device_id']='owner-asset-probe-alias'
            fresh['poll_config']=json.dumps(cfg,separators=(',',':'))
            voucher=json.dumps(fresh,separators=(',',':'))
            assert len(voucher.encode())<=999
            # CE 1.4.9 obtains tenant-scoped persisted service access by
            # exact voucher before calling the plugin. The new harmless cache
            # key must be created normally; an arbitrary voucher is denied by CE.
            plugin=api('GET','/api/v1/service/plugin/info',tenant,query={'service_identifier':'http-poll'})
            plugin_id=plugin['id']; assert re.fullmatch(r'[0-9a-f-]{36}',plugin_id)
            # Positive control: prove the same paginated filter can see the
            # real bound device before accepting an empty probe page.
            total,bound_rows=device_rows(info['access_id'],tenant)
            assert total==1 and bound_rows[0].get('id')==device
            print('PASS P050 bound service-access filter',flush=True)
            probe=api('POST','/api/v1/service/access',tenant,{
                'name':'TP819-LAB-P050-unbound-probe','service_plugin_id':plugin_id,'voucher':voucher
            },headers={'Idempotency-Key':'tp819-lab-p050-v117-unbound-probe'})
            probe_id=probe['id']; assert re.fullmatch(r'[0-9a-f-]{36}',probe_id) and probe_id!=info['access_id']
            def no_probe_binding():
                total,rows=device_rows(probe_id,tenant)
                return total==0 and rows==[]
            def accesses():
                v=api('GET','/api/v1/service/access/list',tenant,query={'service_plugin_id':plugin_id,'page':1,'page_size':10})
                assert isinstance(v,dict) and isinstance(v.get('list'),list)
                return v['list']
            assert tenant_identity(tenant)==owner_identity
            verify_persisted_probe(accesses(),owner_identity[0],plugin_id,info['access_id'],info['voucher'],probe_id,voucher)
            print('PASS P050 persisted probe voucher verified',flush=True)
            assert no_probe_binding()
            print('PASS P050 persisted unbound probe',flush=True)
            n=phase_count(phase)
            if not denied(voucher):
                print('FAIL_GATE P050 fresh discovery admitted not-installed',flush=True)
                raise RuntimeError('fresh key discovery admitted not-installed')
            if phase_count(phase)<=n:
                print('FAIL_GATE P050 fresh discovery no wire request',flush=True)
                raise RuntimeError('fresh key expected contemporaneous fixture request')
            print('PASS P050 not-installed discovery rejected',flush=True)
            assert no_probe_binding()
            api('DELETE','/api/v1/service/access/'+probe_id,tenant)
            remaining=accesses()
            assert not any(a.get('id')==probe_id for a in remaining)
            assert tenant_identity(tenant)==owner_identity
            owners=[a for a in remaining if a.get('id')==info['access_id']]
            assert len(owners)==1 and owners[0].get('voucher')==info['voucher'] and owners[0].get('service_plugin_id')==plugin_id and owners[0].get('tenant_id')==owner_identity[0]
            total,bound_rows=device_rows(info['access_id'],tenant)
            assert total==1 and bound_rows[0].get('id')==device
            print('PASS P050 unbound probe removed',flush=True)
    phase_set('recovery')
    recovery={'house_consumption_w':0,'pv_power_w':0,'battery_power_w':240,'soc_percent':0}
    wait('P050 recovered zero and discharge current/history/online',lambda:phase_count('recovery')>0 and values(recovery) and historical(recovery) and online())
    api('DELETE','/api/v1/device/'+device,tenant)
    wait('P050 unbound discovery',lambda:discovered(False),90)
    print('PASS exact retained signed P050 synthetic stock acceptance',flush=True)
if __name__=='__main__':main()
