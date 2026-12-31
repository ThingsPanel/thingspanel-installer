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
fixture=root.parent/'private'/'p069-fixture'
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
def phase_count(phase,probe=False):
    p=subprocess.run(['docker','logs',sim],capture_output=True,text=True,check=True,timeout=15)
    return sum(l.endswith(('P069_PROBE_PHASE ' if probe else 'P069_PHASE ')+phase) for l in (p.stdout+'\n'+p.stderr).splitlines())
def phase_set(phase):
    assert phase in ('baseline','wrong','missing','unavailable','recovery')
    tmp=fixture/'phase.tmp';tmp.write_text(phase+'\n');tmp.chmod(0o444);tmp.replace(fixture/'phase')
def main():
    x=json.loads(subprocess.check_output(['docker','inspect',sim],timeout=30))[0]
    assert x['Name']=='/'+sim and x['State']['Running'] and set(x['NetworkSettings']['Networks'])=={project+'_thingspanel_network'}
    assert x['NetworkSettings']['Networks'][project+'_thingspanel_network']['IPAddress']=='172.31.219.240'
    assert x['Config']['User']=='65534:65534' and x['HostConfig']['ReadonlyRootfs']
    assert x['HostConfig']['PortBindings'] in (None,{})
    admin,tenant=init()
    catalog=api('GET','/api/v1/plugin/catalog',admin)
    e=[x for x in catalog if x['id']=='http-poll'];assert len(e)==1 and e[0]['version']=='1.1.1' and not e[0].get('installation')
    subprocess.run(['python3',helper,'clean'],check=True)
    row=api('POST','/api/v1/plugin/installs',admin,{'plugin_id':'http-poll','config':{'HTTP_POLL_ALLOWED_CIDRS':'172.31.219.240/32'}},headers={'Idempotency-Key':'tp819-lab-p069-v117'})
    iid=row['id'];assert re.fullmatch(r'[0-9a-f-]{36}',iid)
    def enabled():
        v=api('GET','/api/v1/plugin/installs/'+iid,admin)
        return v['state']=='enabled' and v['desired']=='enabled' and v['health']=='ok' and v['version']=='1.1.1'
    wait('stock install enabled exact 1.1.1',enabled)
    subprocess.run(['python3',helper,'running'],check=True)
    subprocess.run([sys.executable,sys.argv[1]],check=True,stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable,'tools/scope_sync.py','once','--stack-dir',str(root)],check=True,stdout=subprocess.DEVNULL)
    state=read_private('p001-bound-ids.json');assert set(state)=={'P069'}
    info=state['P069'];device=info['device_id']
    base=info['expected'];assert len(base)==5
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
    wait('P069 bound discovery',lambda:discovered(True))
    wait('P069 five current fields independent directions',lambda:values(base))
    wait('P069 five historical fields',lambda:historical(base))
    wait('P069 online',online)
    def hist_snapshot():
        return {k:sorted((str(q['ts']),q['value']) for q in hist) for k,hist in history().items()}
    for phase,poison in [('wrong',[808,708,88,50.88,8]),('missing',[809,709,89,50.89,9]),('unavailable',[])]:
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
        print('PASS P069 '+('503 polled rejected' if phase=='unavailable' else phase+' serial polled rejected'),flush=True)
        if phase=='wrong':
            # Exact 1.1.1 ListDevices shares stateFor/groupKey and samplesDue
            # with collection. Existing key may return cached error without a
            # wire request, so check both real bound key and fresh discovery key.
            def require_denied(label,voucher=None):
                try:
                    got=discovery(voucher)
                except RuntimeError as exc:
                    # CE service_access.go:306–308 maps connector refusal
                    # to 105001; reject DB/auth/transport/other failures.
                    if not re.fullmatch(r'GET /api/v1/service/access/device/list: (?:returned code 105001|HTTP [0-9]{3}, code 105001)',str(exc)):
                        print('FAIL_GATE P069 '+label+' discovery not connector error',flush=True)
                        raise RuntimeError(label+' key did not produce connector refusal') from None
                    return
                if not (isinstance(got,dict) and got.get('list')==[]):
                    print('FAIL_GATE P069 '+label+' discovery admitted wrong serial',flush=True)
                    raise RuntimeError(label+' key discovery admitted wrong serial')
            require_denied('existing')
            print('PASS P069 existing wrong serial discovery rejected',flush=True)
            fresh=json.loads(info['voucher'])
            cfg=json.loads(fresh['poll_config'])
            assert cfg['static_device_id']=='owner-asset-alias' and cfg['success_value']=='FAKE-OWNER001'
            cfg['static_device_id']='owner-asset-probe-alias'
            assert cfg['endpoint']=='http://172.31.219.240:8080/properties/report'
            cfg['endpoint']='http://172.31.219.240:8081/properties/report'
            fresh['poll_config']=json.dumps(cfg,separators=(',',':'))
            voucher=json.dumps(fresh,separators=(',',':'))
            assert len(voucher.encode())<=999
            # CE 1.4.9 resolves discovery by exact persisted tenant voucher
            # before invoking the connector. A distinct unbound access is
            # required for the fresh group key; do not change original access.
            plugin=api('GET','/api/v1/service/plugin/info',tenant,query={'service_identifier':'http-poll'})
            plugin_id=plugin['id'];assert re.fullmatch(r'[0-9a-f-]{36}',plugin_id)
            print('PASS P069 probe service registry validated',flush=True)
            probe=api('POST','/api/v1/service/access',tenant,{'name':'TP819-LAB-P069-fresh-discovery','service_plugin_id':plugin_id,'voucher':voucher},headers={'Idempotency-Key':'tp819-lab-p069-v117-fresh-discovery'})
            probe_id=probe['id'];assert re.fullmatch(r'[0-9a-f-]{36}',probe_id) and probe_id!=info['access_id']
            print('PASS P069 probe create response validated',flush=True)
            def registered_probe():
                page=api('GET','/api/v1/service/access/list',tenant,query={'service_plugin_id':plugin_id,'page':1,'page_size':10})
                assert isinstance(page,dict) and isinstance(page.get('list'),list)
                original=[r for r in page['list'] if r.get('id')==info['access_id']]
                assert len(original)==1 and original[0].get('voucher')==info['voucher'] and original[0].get('service_plugin_id')==plugin_id
                owner_tenant=original[0].get('tenant_id')
                assert isinstance(owner_tenant,str) and owner_tenant
                rows=[r for r in page['list'] if r.get('id')==probe_id]
                if rows: assert len(rows)==1 and rows[0].get('voucher')==voucher and rows[0].get('service_plugin_id')==plugin_id and rows[0].get('tenant_id')==owner_tenant
                return bool(rows)
            assert registered_probe()
            print('PASS P069 probe persisted exact tenant voucher',flush=True)
            # CE /device/list is an unrelated unbound gateway array, never
            # use it for service_access_id. /device is the tenant paged route.
            def page_for_access(access_id):
                return api('GET','/api/v1/device',tenant,query={'service_access_id':access_id,'page':1,'page_size':10})
            def assert_unbound_probe():
                positive=page_for_access(info['access_id'])
                assert positive['total']==1 and len(positive['list'])==1 and positive['list'][0]['id']==device
                page=page_for_access(probe_id)
                assert page['total']==0 and 'list' in page and page['list'] in ([],None)
            assert_unbound_probe()
            print('PASS P069 separate unbound probe access created',flush=True)
            n=phase_count(phase,probe=True)
            assert n==0, 'unbound probe already received traffic'
            require_denied('fresh',voucher)
            if phase_count(phase,probe=True)<=n:
                print('FAIL_GATE P069 fresh discovery no wire request',flush=True)
                raise RuntimeError('fresh key expected contemporaneous fixture request')
            print('PASS P069 wrong serial discovery rejected',flush=True)
            assert_unbound_probe()
            api('DELETE','/api/v1/service/access/'+probe_id,tenant)
            assert not registered_probe()
            print('PASS P069 separate unbound probe access removed',flush=True)
    phase_set('recovery')
    recovery={'pack_input_power_w':0,'output_pack_power_w':240,'battery_soc_pct':0,'battery_voltage_v':49.25,'battery_pack_count':1}
    wait('P069 recovered zero input nonzero output current/history/online',lambda:phase_count('recovery')>0 and values(recovery) and historical(recovery) and online())
    api('DELETE','/api/v1/device/'+device,tenant)
    wait('P069 unbound discovery',lambda:discovered(False),90)
    print('PASS exact retained signed P069 synthetic stock acceptance',flush=True)
if __name__=='__main__':main()
