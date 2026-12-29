import datetime,json,secrets,ssl,subprocess,tempfile,threading,time,unittest,uuid
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from bridge import Binding
from tp_telemetry import Point
from tp_broker import Scope,Command,StockTransport,ScopedBroker

class TLSFixture:
    def __enter__(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name);self.cert=p/'ca.pem';key=p/'key.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',str(key),'-out',str(self.cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.mode='good';self.key=secrets.token_hex(32);self.value=False;self.observed=time.time()-1;self.posts=[];self.calls=[];self.mid=str(uuid.uuid4());self.posted=threading.Event();self.release=threading.Event();self.delayed=False
        fixture=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def output(self,data,status=200):
                if status==302:self.send_response(status);self.send_header('Location','https://localhost:9/not-allowed');self.end_headers();return
                body=json.dumps({'code':200,'data':data}).encode();self.send_response(status);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            def check(self):
                fixture.calls.append((self.command,self.path));return self.headers.get('x-api-key')==fixture.key
            def do_GET(self):
                if not self.check():self.output(None,403);return
                if self.path=='/api/v1/telemetry/datas/current/dev-a':
                    if fixture.mode=='redirect':self.output(None,302);return
                    self.output([{'tenant_id':'tenant-b' if fixture.mode=='foreign' else 'tenant-a','device_id':'dev-a','key':'power','value':fixture.value,'ts':datetime.datetime.fromtimestamp(fixture.observed,datetime.timezone.utc).isoformat()}]);return
                if self.path=='/api/v1/command/datas/status/'+fixture.mid:
                    self.output({'message_id':fixture.mid,'device_id':'dev-b' if fixture.mode=='wrong-receipt' else 'dev-a','status':'device_reported_failure' if fixture.mode=='failed' else 'device_reported_success'});return
                self.output(None,404)
            def do_POST(self):
                if not self.check() or self.path!='/api/v1/command/datas/pub':self.output(None,403);return
                body=json.loads(self.rfile.read(int(self.headers['Content-Length'])));fixture.posts.append(body);fixture.posted.set()
                if fixture.mode=='held':fixture.release.wait(1)
                if fixture.mode=='ambiguous':self.output(None,503);return
                if fixture.mode=='delayed':
                    def report():
                        time.sleep(.18);fixture.value=json.loads(body['value'])['on'];fixture.observed=time.time();fixture.delayed=True
                    threading.Thread(target=report,daemon=True).start()
                elif fixture.mode not in ('stale','failed'):
                    fixture.value=json.loads(body['value'])['on'];fixture.observed=time.time()
                self.output({'message_id':fixture.mid,'status':'accepted'})
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(self.cert,key);self.server.socket=ctx.wrap_socket(self.server.socket,server_side=True)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start();self.url=f'https://localhost:{self.server.server_port}';return self
    def __exit__(self,*x):self.release.set();self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()

class BrokerTest(unittest.TestCase):
    def broker(self,f):
        b=Binding(2,'tenant-a','dev-a','Lab switch','switch',True);cap=secrets.token_bytes(32)
        return ScopedBroker(StockTransport(f.url,f.key,ca_file=f.cert),'tenant-a',[Scope(b,(Point('power','on'),),(Command('on','set_power','on'),))],cap),cap
    def test_actual_tls_valid_and_denied(self):
        with TLSFixture() as f:
            b,cap=self.broker(f)
            for args in [(b'x'*32,'dev-a'),(cap,'dev-b')]:
                with self.assertRaises(PermissionError):b.snapshot(*args)
            for field,v in [('temperature',1),('on',1)]:
                with self.assertRaises(PermissionError):b.command(cap,'dev-a',field,v)
            self.assertEqual(f.calls,[])
            self.assertFalse(b.snapshot(cap,'dev-a')['data']['on'])
            self.assertTrue(b.command(cap,'dev-a','on',True)['data']['on'])
            self.assertEqual(len(f.posts),1);body=f.posts[0];self.assertEqual(body['identify'],'set_power');self.assertEqual(json.loads(body['value']),{'on':True});self.assertGreater(body['expires_at'],time.time()*1000)
            b.revoke();n=len(f.calls)
            with self.assertRaises(PermissionError):b.snapshot(cap,'dev-a')
            self.assertEqual(len(f.calls),n)
    def test_no_optimistic_success_or_retry(self):
        with TLSFixture() as f:
            for mode in ('stale','wrong-receipt','failed','ambiguous','foreign','redirect'):
                with self.subTest(mode=mode):
                    b,cap=self.broker(f);f.mode=mode;f.value=True;f.observed=time.time()-1;n=len(f.posts)
                    with self.assertRaises(Exception):b.command(cap,'dev-a','on',True)
                    self.assertEqual(len(f.posts)-n,0 if mode in ('foreign','redirect') else 1)
    def test_revoke_and_concurrent_operation(self):
        with TLSFixture() as f:
            b,cap=self.broker(f);f.mode='held';errors=[]
            def work():
                try:b.command(cap,'dev-a','on',True)
                except Exception as e:errors.append(type(e))
            t=threading.Thread(target=work);t.start();self.assertTrue(f.posted.wait(2))
            with self.assertRaises(RuntimeError):b.command(cap,'dev-a','on',False)
            b.revoke();f.release.set();t.join(4);self.assertEqual(errors,[PermissionError]);self.assertEqual(len(f.posts),1)
    def test_receipt_before_observation_no_second_write(self):
        with TLSFixture() as f:
            b,cap=self.broker(f);f.mode="delayed"
            self.assertTrue(b.command(cap,"dev-a","on",True)["data"]["on"]);self.assertTrue(f.delayed);self.assertEqual(len(f.posts),1)
    def test_tls_untrusted_and_wrong_key(self):
        with TLSFixture() as f:
            with self.assertRaises(Exception):StockTransport(f.url,f.key).request('GET','/api/v1/telemetry/datas/current/dev-a')
            with self.assertRaises(Exception):StockTransport(f.url,'invalid',ca_file=f.cert).request('GET','/api/v1/telemetry/datas/current/dev-a')
if __name__=='__main__':unittest.main(verbosity=2)
