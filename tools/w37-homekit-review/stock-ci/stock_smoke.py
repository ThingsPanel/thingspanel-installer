"""Disjoint, disposable CI stack only. Exercise actual stock HTTP API, native
broker, owner-created v1.4.9 API key and W37 scoped async HAP bridge. Never
run against a customer or a configured non-loopback platform.
"""
import os,sys,re,subprocess,json,ssl,socket,threading,time,uuid,secrets,asyncio,tempfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.request import Request,urlopen
import paho.mqtt.client as mqtt
from lab_api import api,init,ROOT
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from bridge import Binding,build
from tp_telemetry import Point
from tp_broker import Scope,Command,StockTransport,ScopedBroker
from tls_ipc import TLSBroker,TLSBridgeClient
from async_bridge import DeferredDriver,CachedSource
from test_tls_ipc import certificates
from secure_state import ScopedEncoder,state_path
from pair_setup_fixture import FixtureEnrollment
from hap_client import LightClient

# Explicit safety guard: only dedicated ephemeral CI runner with official stack.
assert os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('RUNNER_OS')=='Linux'
assert re.fullmatch(r'tp819-ci-[0-9]+-[0-9]+',os.environ['TP819_PROJECT'])
assert ROOT==Path(os.environ['RUNNER_TEMP'])/os.environ['TP819_PROJECT']/'stack'
assert os.getenv('TP819_LAB_API_BASE','http://127.0.0.1:58140')=='http://127.0.0.1:58140'

def mark(name):print("GATE "+name,flush=True)

def prepare():
    mark("login")
    admin,tenant=init();tid=api('GET','/api/v1/user/tenant/id',tenant);assert isinstance(tid,str) and tid
    mark("tenant identity")
    number='W37-LAB-'+secrets.token_hex(5);user='w37-'+secrets.token_hex(9);pw=secrets.token_hex(24)
    device=api('POST','/api/v1/device',tenant,{'name':'W37 CI synthetic switch','protocol':'MQTT','access_way':'A','device_number':number,'voucher':json.dumps({'username':user,'password':pw})});assert isinstance(device,dict) and device['tenant_id']==tid
    mark("device created")
    device_id=device['id'];assert re.fullmatch(r'[A-Za-z0-9_-]{8,36}',device_id)
    # Dedicated owner key, never copied to the HAP client; exact fresh key row only.
    name='w37-ci-'+secrets.token_hex(6);api('POST','/api/v1/open/keys',tenant,{'tenant_id':tid,'name':name});rows=api('GET','/api/v1/open/keys',tenant,query={'page':1,'page_size':20})['list'];keys=[r for r in rows if r.get('name')==name and r.get('tenant_id')==tid];assert len(keys)==1 and keys[0]['status']==1
    key=keys[0]['api_key'];assert key
    mark('owner API key created')
    # Verify platform-provided actual connection topic rather than inventing ACL.
    topics=api('GET','/api/v1/device/connection/topics/'+device_id,tenant);assert topics['available'] is True;it=topics['items'];assert any(x['topic']=='devices/telemetry' and x['direction']=='publish' for x in it);assert any(x['topic']=='devices/command/'+number+'/+' and x['direction']=='subscribe' for x in it)
    mark('native topic authorization read')
    subprocess.run([sys.executable,'config/native/prepare.py','--sync-scope'],cwd=ROOT,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    mark("broker scope synchronized")
    return tenant,tid,device_id,number,user,pw,keys[0]['id'],key

class DeviceFixture:
    def __init__(self,n,user,pw):
        self.n=n;self.on=False;self.count=0;self.ready=threading.Event();self.failed=threading.Event();self.client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id='w37-lab-'+secrets.token_hex(5),protocol=mqtt.MQTTv311);self.client.username_pw_set(user,pw)
        self.client.on_connect=self.connect;self.client.on_subscribe=self.subscribe;self.client.on_message=self.message
    def connect(self,c,u,f,rc,props):
        if rc.is_failure:self.failed.set();return
        c.subscribe('devices/command/'+self.n+'/+',qos=1)
    def subscribe(self,c,u,mid,codes,props):
        if any(x.is_failure for x in codes):self.failed.set();return
        self.ready.set()
    def message(self,c,u,m):
        try:
            cmd=json.loads(m.payload);assert cmd['method']=='set_power' and type(cmd['params']['on']) is bool;mid=m.topic.split('/')[-1];assert str(uuid.UUID(mid))==mid
            self.on=cmd['params']['on'];self.count+=1
            # Publish actual observed state, then acknowledge. No optimistic echo by bridge.
            c.publish('devices/telemetry',json.dumps({'power':self.on}),qos=1);c.publish('devices/command/response/'+mid,'{"result":0}',qos=1)
        except Exception:self.failed.set()
    def open(self):
        self.client.connect('127.0.0.1',58148,20);self.client.loop_start();assert self.ready.wait(20) and not self.failed.is_set()
        p=self.client.publish('devices/telemetry','{"power":false}',qos=1);p.wait_for_publish(5);assert p.is_published()
    def report(self):
        p=self.client.publish('devices/telemetry',json.dumps({'power':self.on,'temperature':22.4}),qos=1)
        p.wait_for_publish(5);assert p.is_published()
    def close(self):self.client.disconnect();self.client.loop_stop()

# Exact TLS boundary for broker: bridge receives no key. Frontend stock HTTP is
# bound loopback; this CI-only TLS shim adds verified local TLS without changing
# backend API payloads. Only the four exact allowlisted routes; no redirects.
class LoopbackStockTLS:
    def __init__(self,root,device):
        self.root=Path(root);self.cert=self.root/'server.pem';self.ca=self.root/'ca.pem';allowed='/api/v1/telemetry/datas/current/'+device
        class Forward(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def do_GET(self):self.forward()
            def do_POST(self):self.forward()
            def forward(self):
                if not ((self.command=='GET' and (self.path==allowed or re.fullmatch(r'/api/v1/command/datas/status/[0-9a-f-]{36}',self.path))) or (self.command=='POST' and self.path=='/api/v1/command/datas/pub')):
                    self.send_error(404);return
                import urllib.request
                from lab_api import OPENER
                size=int(self.headers.get('Content-Length','0'));assert size<=16384
                body=self.rfile.read(size) if size else None
                req=Request('http://127.0.0.1:58140'+self.path,method=self.command,headers={'x-api-key':self.headers['x-api-key'],'Content-Type':'application/json'},data=body)
                try:
                    with OPENER.open(req,timeout=5) as r:raw=r.read(262145);status=r.status
                except urllib.error.HTTPError as e:status=e.code;raw=b'{}'
                if len(raw)>262144:self.send_error(502);return
                self.send_response(status);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Forward);ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(self.cert,self.root/'server.key');self.server.socket=ctx.wrap_socket(self.server.socket,server_side=True);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.address=f'https://localhost:{self.server.server_port}'
    def __enter__(self):self.thread.start();return self
    def __exit__(self,*a):self.server.shutdown();self.server.server_close();self.thread.join()

async def test(tenant,tid,device,num,user,pw,keyid,key):
    fixture=DeviceFixture(num,user,pw);mark("connecting synthetic MQTT")
    try:
        fixture.open();mark("MQTT CONNECT and SUBACK plus PUBACK")
        for attempt in range(90):
            if attempt%10==0:fixture.report() # permitted periodic synthetic state, never repeat command
            rows=api('GET','/api/v1/telemetry/datas/current/'+device,tenant)
            if any(r.get('key')=='power' and r.get('value') is False and r.get('tenant_id')==tid for r in rows):break
            await asyncio.sleep(.3)
        else:
            # Tenant-safe structural diagnostics only, no payloads or real IDs.
            if type(rows) is list:
                print('GATE initial current rows '+str(len(rows)),flush=True)
                print('GATE power rows '+str(sum(r.get('key')=='power' for r in rows)),flush=True)
                print('GATE matching scope rows '+str(sum(r.get('tenant_id')==tid and r.get('device_id')==device for r in rows)),flush=True)
                print('GATE boolean rows '+str(sum(type(r.get('value')) is bool for r in rows)),flush=True)
                print('GATE numeric rows '+str(sum(type(r.get('value')) in (int,float) for r in rows)),flush=True)
            # Read-only fixture DB diagnostics to distinguish ingress from writer/API.
            # The service is the ephemeral test stack, ID comes from strict UUID-like guard.
            for table in ('telemetry_current_datas','telemetry_datas','broker_ingress_receipts','broker_telemetry_activity'):
                q=f"SELECT COUNT(*) FROM {table} WHERE device_id='{device}' AND tenant_id='{tid}'"
                assert re.fullmatch(r'[A-Za-z0-9_-]{1,36}',tid)
                try:
                    v=subprocess.check_output(['docker','compose','exec','-T','postgres','psql','-U','postgres','-d','ThingsPanel','-Atqc',q],cwd=ROOT,stderr=subprocess.DEVNULL,timeout=6).decode().strip()
                    if v.isdigit():print('GATE DB '+table+' '+v,flush=True)
                except Exception:print('GATE DB '+table+' unavailable',flush=True)
            raise AssertionError('native MQTT initial telemetry not read back')
        print('PASS actual stock MQTT owner telemetry')
        with tempfile.TemporaryDirectory() as temp,tempfile.TemporaryDirectory() as state:
            root=Path(temp);server,client,_,cp,sp=certificates(root);mark('local TLS generated')
            with LoopbackStockTLS(root,device) as https:
                b=Binding(2,tid,device,'CI switch','switch',True);cap=secrets.token_bytes(32);br=ScopedBroker(StockTransport(https.address,key,ca_file=str(root/'ca.pem')),tid,[Scope(b,(Point('power','on'),),(Command('on','set_power','on'),))],cap)
                srv=TLSBroker(br,server,cp);port=await srv.start();source=CachedSource(TLSBridgeClient(port,client,sp,cap),[b]);await source.refresh(b);mark("actual owner key telemetry via mTLS")
                with socket.socket() as s:s.bind(('127.0.0.1',0));hap=s.getsockname()[1]
                d=DeferredDriver(address='127.0.0.1',listen_address='127.0.0.1',port=hap,persist_file=state_path(state),encoder=ScopedEncoder(secrets.token_bytes(32),tid,'w37-ci',[b]),loop=asyncio.get_running_loop());d.safe_mode=True;v=build(d,tid,[b],source);iid=v.accessories[2].iid_manager.get_iid(v.accessories[2].fields['on']);d.aio_stop_event=asyncio.Event();await d.http_server.async_start(d.loop);c=None
                try:
                    d.open_fixture_enrollment();rec=await FixtureEnrollment(expected_id=d.state.mac,port=hap).setup(d.state.pincode.decode());c=LightClient(rec,['127.0.0.1'],laboratory=True);p=c.pairing;await p.list_accessories_and_characteristics();mark("encrypted HAP pairing and list")
                    assert (await p.get_characteristics([(2,iid)]))[(2,iid)]['value'] is False
                    mark("HAP initial state read")
                    assert await p.put_characteristics([(2,iid,True)])=={};assert fixture.on and fixture.count==1 and not fixture.failed.is_set()
                    assert (await p.get_characteristics([(2,iid)]))[(2,iid)]['value'] is True
                    print('PASS actual stock API key + durable command + native MQTT ACK + independent observed state + encrypted HAP')
                    api('PUT','/api/v1/open/keys',tenant,{'id':keyid,'status':0})
                    denied=await p.put_characteristics([(2,iid,False)]);assert denied[(2,iid)]['status']!=0 and fixture.count==1
                    print('PASS actual revoked API key cannot execute new command')
                finally:
                    if c:await c.close()
                    d.aio_stop_event.set();d.http_server.async_stop();await srv.stop()
    finally:fixture.close()
if __name__=='__main__':
    try:asyncio.run(test(*prepare()))
    except Exception as exc:
        import traceback
        # Only exception class and local code line: never payload, key, device id or traceback text.
        frames=[x for x in traceback.extract_tb(exc.__traceback__) if Path(x.filename).name in ('stock_smoke.py','lab_api.py','tp_broker.py','tp_telemetry.py','tls_ipc.py','async_bridge.py')]
        print('DIAG '+type(exc).__name__+' '+','.join(Path(x.filename).name+':'+str(x.lineno) for x in frames),flush=True)
        raise SystemExit(1)
