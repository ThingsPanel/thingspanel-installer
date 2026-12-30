from lab_api import *
import subprocess
admin,_=init()
catalog=api('GET','/api/v1/plugin/catalog',admin)
e=[r for r in catalog if r['id']=='http-poll']
assert len(e)==1 and e[0]['version']=='1.1.1' and not e[0].get('installation')
helper=os.environ['TP819_OFFICIAL_SMOKE_HELPER']
subprocess.run(['python3',helper,'clean'],check=True)
r=api('POST','/api/v1/plugin/installs',admin,{'plugin_id':'http-poll','config':{'HTTP_POLL_ALLOWED_CIDRS':'172.31.219.240/32'}},headers={'Idempotency-Key':'tp819-p078-v117-install'})
assert r.get('id')
end=time.monotonic()+300
while time.monotonic()<end:
    v=api('GET','/api/v1/plugin/installs/'+r['id'],admin)
    if v['state']=='enabled' and v['desired']=='enabled' and v['health']=='ok' and v['version']=='1.1.1':
        assert v['generation']>0
        subprocess.run(['python3',helper,'running'],check=True)
        print('PASS exact signed P001 1.1.1 installed enabled healthy',flush=True)
        break
    assert v['state'] not in ('failed','disabled','error')
    time.sleep(3)
else: raise RuntimeError('install timed out')
