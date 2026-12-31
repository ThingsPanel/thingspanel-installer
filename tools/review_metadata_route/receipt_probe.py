"""Real private stock operation receipt routing test, no device runtime or raw data.

Only normal owner APIs, synthetic disabled metadata-only device and one async
raw export. Test receipt identity, NOT completion of the export.
"""
import datetime as dt
import json
import os
from pathlib import Path
import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

FRONT='http://127.0.0.1:58140'
BACK='http://127.0.0.1:58145'
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kw): return None
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
def require(test,label):
    if not test:raise SystemExit('FAIL RECEIPT GATE '+label)
def http(base,method,path,token=None,body=None,query=None,key=False):
    require(base in (FRONT,BACK) and path.startswith('/api/'),'endpoint')
    headers={'Accept':'application/json'}
    if token:headers['Authorization' if base==FRONT else 'x-token']='Bearer '+token if base==FRONT else token
    if key:headers['Idempotency-Key']='tp819-'+uuid.uuid4().hex
    if body is not None:headers['Content-Type']='application/json'
    if query:path+='?'+urllib.parse.urlencode(query)
    req=urllib.request.Request(base+path,method=method,headers=headers,data=None if body is None else json.dumps(body).encode())
    try:
        with OPENER.open(req,timeout=20) as res:
            status=res.status; h=dict(res.headers); data=res.read(4<<20)
    except urllib.error.HTTPError as e:
        status=e.code;h=dict(e.headers);data=e.read(1<<16)
    except Exception:raise SystemExit('FAIL RECEIPT GATE transport') from None
    try:parsed=json.loads(data)
    except (ValueError,UnicodeError):parsed={}
    return status,h,parsed
def legacy(method,path,token=None,body=None,query=None):
    s,_,x=http(BACK,method,path,token,body,query)
    require(s==200 and isinstance(x,dict) and x.get('code',0) in (0,200,'0','200'),'legacy-owner-api')
    return x.get('data',x)
def login(creds):
    x=legacy('POST','/api/v1/login',body=creds)
    require(isinstance(x,dict) and isinstance(x.get('token'),str) and x['token'],'owner-login')
    return x['token']
def owner_raw(admin,email):
    data=legacy('GET','/api/v1/user',admin,query={'email':email,'page':1,'page_size':10})
    rows=data.get('list',[]) if isinstance(data,dict) else []
    hits=[x for x in rows if x.get('email')==email and x.get('authority')=='TENANT_ADMIN']
    require(len(hits)==1 and re.fullmatch('[0-9a-f]{8}',hits[0].get('tenant_id','')) is not None,'actual-tenant')
    return hits[0]['tenant_id']
def normalized(raw):return str(uuid.uuid5(uuid.NAMESPACE_OID,'thingspanel/community/tenant/'+raw))
def ident(value):
    try:return isinstance(value,str) and str(uuid.UUID(value))==value
    except ValueError:return False
def private_save(path,value):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:json.dump(value,f)
def setup(folder):
    require(legacy('GET','/api/v1/sys_version').get('version')=='v1.4.9','stock-version')
    require(legacy('GET','/api/v1/tenant/setup-state').get('has_admin') is False,'fresh-stock')
    creds={k:{'email':f'tp819-route-{k}@example.invalid','password':'Aa9!'+secrets.token_hex(12)} for k in ('admin','owner','foreign')}
    init=legacy('POST','/api/v1/tenant/super-admin/init',body={**creds['admin'],'confirm_password':creds['admin']['password']})
    require(bool(init.get('token')),'admin-init')
    admin=login(creds['admin']);users={}
    for k,p in [('owner','2025550100'),('foreign','2025550101')]:
        c=creds[k]
        legacy('POST','/api/v1/user',admin,{**c,'name':'TP819 receipt lab '+k,'phone_number':p,'remark':'isolated synthetic fixture only'})
        users[k]={'token':login(c),'tenant':normalized(owner_raw(admin,c['email']))}
    require(users['owner']['tenant']!=users['foreign']['tenant'],'separate-tenants')
    owner=users['owner'];token=owner['token']
    status,_,body=http(FRONT,'POST','/api/v2/devices',token,
      {'name':'TP819 receipt metadata only','deviceKind':'standalone','initialAdministrativeState':'disabled','deviceParameters':{}},key=True)
    d=body.get('data',{}) if isinstance(body,dict) else {}
    require(status in (200,201) and ident(d.get('id')) and d.get('tenantId')==owner['tenant'],'device-created')
    require(d.get('activationState')=='inactive' and d.get('administrativeState')=='disabled' and d.get('runtimeRef') is None and d.get('templateId') is None,'device-inactive-no-runtime')
    did=d['id']
    # >24h raw request invokes normal async export acceptance. No runtime
    # registered, no data inserted, no download; worker outcome not claimed.
    end=dt.datetime.now(dt.timezone.utc)-dt.timedelta(minutes=1)
    start=end-dt.timedelta(hours=25)
    plan={'kind':'telemetry','identifiers':['tp819_fixture_no_data'],'from':start.isoformat(),'to':end.isoformat(),'format':'csv','aggregation':'raw','window':None}
    s,h,x=http(FRONT,'POST','/api/v2/devices/'+did+'/reading-exports',token,plan,key=True)
    op=x.get('data',{}) if isinstance(x,dict) else {}
    require(s==202 and ident(op.get('id')) and op.get('tenantId')==owner['tenant'] and op.get('resourceId')==did and op.get('kind')=='device_export','actual-operation-accepted')
    loc=h.get('Location') or h.get('location')
    require(loc=='/api/v2/metadata-operations/'+op['id'],'actual-location')
    private_save(folder/'state.json',{'users':users,'device':did,'operation':op['id'],'location':loc})
    print('PASS GATE actual ordinary owners, inactive metadata-only device and genuine async operation receipt')
def matching(body,st):
    d=body.get('data',{}) if isinstance(body,dict) else {}
    return isinstance(d,dict) and d.get('id')==st['operation'] and d.get('tenantId')==st['users']['owner']['tenant'] and d.get('resourceId')==st['device'] and d.get('kind')=='device_export'
def old(folder):
    st=json.loads((folder/'state.json').read_text())
    s,_,x=http(FRONT,'GET',st['location'],st['users']['owner']['token'])
    require(s in (400,401,403,404,405) and not matching(x,st),'old-route-not-native')
    print('PASS GATE old stock frontend cannot read exact accepted native operation')
def patched(folder):
    st=json.loads((folder/'state.json').read_text())
    s,_,x=http(FRONT,'GET',st['location'],st['users']['owner']['token'])
    require(s==200 and matching(x,st),'patched-owner-receipt')
    for key,token,statuses in [('foreign',st['users']['foreign']['token'],(403,404)),('no-bearer',None,(401,))]:
        s,_,x=http(FRONT,'GET',st['location'],token)
        require(s in statuses and not matching(x,st),'patched-'+key+'-denied')
    s,_,x=http(FRONT,'GET','/api/v2/devices/'+st['device'],st['users']['owner']['token'])
    d=x.get('data',{}) if isinstance(x,dict) else {}
    require(s==200 and d.get('id')==st['device'] and d.get('activationState')=='inactive' and d.get('runtimeRef') is None and d.get('administrativeState')=='disabled','still-inactive')
    print('PASS GATE patched frontend owner exact receipt, foreign and no bearer denied, device still inactive')
if __name__=='__main__':
    require(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_REPOSITORY')=='ThingsPanel/thingspanel-installer' and os.environ.get('TP819_ROUTE_REVIEW')=='1','runner')
    folder=Path(os.environ['TP819_ROUTE_PRIVATE'])
    require(folder.is_dir() and folder.stat().st_mode&0o077==0,'private-state')
    try:{'setup':setup,'old':old,'patched':patched}[sys.argv[1]](folder)
    except SystemExit:raise
    except Exception:raise SystemExit('FAIL RECEIPT GATE unexpected') from None
