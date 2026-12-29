import json, urllib.request, urllib.error, urllib.parse, pathlib, secrets, os, time
FRONTEND='http://127.0.0.1:58140'
BACKEND='http://127.0.0.1:58145'
BASE=os.environ.get('TP819_LAB_API_BASE',FRONTEND)
if BASE not in (FRONTEND,BACKEND): raise AssertionError('not dedicated lab')
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
ROOT=pathlib.Path(os.environ['TP819_LAB_DIR']).resolve()
def api(method,path,token=None,body=None,base=BASE,headers=None,query=None,timeout=25):
    if not path.startswith('/api/') and path!='/health': raise AssertionError('only lab endpoints')
    if base not in (FRONTEND,BACKEND): raise AssertionError('not the dedicated lab')
    h={'Accept':'application/json'}
    if body is not None: h['Content-Type']='application/json'
    if token: h['x-token']=token
    if headers: h.update(headers)
    if query: path+='?'+urllib.parse.urlencode(query)
    req=urllib.request.Request(base+path,method=method,headers=h,data=None if body is None else json.dumps(body).encode())
    try:
        with OPENER.open(req,timeout=timeout) as resp:
            raw=resp.read(2**22)
            result=json.loads(raw)
            status=resp.status
    except urllib.error.HTTPError as exc:
        status=exc.code
        try: result=json.loads(exc.read(100000))
        except: result={}
        raise RuntimeError(f'{method} {path.split("?")[0]}: HTTP {status}, code {result.get("code")}') from None
    if isinstance(result,dict) and 'code' in result and result['code'] not in (0,200,'0','200'):
        raise RuntimeError(f'{method} {path.split("?")[0]}: returned code {result.get("code")}')
    return result.get('data',result) if isinstance(result,dict) else result
def read_private(name):
    return json.loads((ROOT/name).read_text())
def save_private(name,data):
    p=ROOT/name
    f=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(f,'w') as s:json.dump(data,s,indent=2)
    p.chmod(0o600)
def credentials():
    p=ROOT/'lab-login.private.json'
    if p.exists(): return read_private(p.name)
    obj={'admin':{'email':'tp819-lab-admin@example.invalid','password':'Aa9!'+secrets.token_hex(9)},'tenant':{'email':'tp819-lab-tenant@example.invalid','password':'Aa9!'+secrets.token_hex(9)}}
    save_private(p.name,obj)
    return obj
def login(login_data,base=BASE):
    res=api('POST','/api/v1/login',body=login_data,base=base)
    assert isinstance(res,dict) and res.get('token')
    return res['token']
def init():
    creds=credentials()
    setup=api('GET','/api/v1/tenant/setup-state')
    assert isinstance(setup,dict)
    print('Lab initial setup', {k:setup.get(k) for k in ('has_admin','entry')})
    if not setup.get('has_admin'):
        data=api('POST','/api/v1/tenant/super-admin/init',body={**creds['admin'],'confirm_password':creds['admin']['password']})
        assert data.get('token');print('Created local lab-only super admin via official init endpoint')
    admin=login(creds['admin']);print('Local super-admin login OK')
    try:
        tenant=login(creds['tenant']);print('Existing lab tenant login OK')
    except RuntimeError:
        # Create only dedicated fresh test user (confirmed not existing from prior run).
        listdata=api('GET','/api/v1/user',admin,query={'email':creds['tenant']['email'],'page':1,'page_size':10})
        rows=listdata.get('list',[]) if isinstance(listdata,dict) else (listdata or [])
        if rows:raise RuntimeError('lab tenant exists but login failed, will not recreate')
        api('POST','/api/v1/user',admin,{**creds['tenant'],'name':'TP819 Lab Tenant','phone_number':'2025550100','remark':'isolated local-only test tenant'})
        tenant=login(creds['tenant']);print('Created local dedicated test tenant; login OK')
    return admin,tenant
