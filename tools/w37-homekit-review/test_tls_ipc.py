import asyncio,ssl,hashlib,secrets,tempfile,unittest,subprocess
from pathlib import Path
from tls_ipc import TLSBroker,TLSBridgeClient
from test_tp_broker import TLSFixture,BrokerTest

def certificates(root):
    p=Path(root)
    def run(*a):subprocess.run(['openssl',*a],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    run('req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=IPC test CA','-keyout',str(p/'ca.key'),'-out',str(p/'ca.pem'))
    for name in ('server','client','foreign'):
        run('req','-newkey','rsa:2048','-nodes','-subj','/CN=localhost','-keyout',str(p/(name+'.key')),'-out',str(p/(name+'.csr')))
        ext=p/(name+'.ext');ext.write_text('subjectAltName=DNS:localhost\nextendedKeyUsage='+('serverAuth' if name=='server' else 'clientAuth')+'\n')
        run('x509','-req','-in',str(p/(name+'.csr')),'-CA',str(p/'ca.pem'),'-CAkey',str(p/'ca.key'),'-CAcreateserial','-days','1','-extfile',str(ext),'-out',str(p/(name+'.pem')))
    def pin(name):return hashlib.sha256(ssl.PEM_cert_to_DER_cert((p/(name+'.pem')).read_text())).digest()
    def client(name):
        x=ssl.create_default_context(cafile=str(p/'ca.pem'));x.load_cert_chain(p/(name+'.pem'),p/(name+'.key'));return x
    server=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);server.verify_mode=ssl.CERT_REQUIRED;server.load_verify_locations(p/'ca.pem');server.load_cert_chain(p/'server.pem',p/'server.key')
    return server,client('client'),client('foreign'),pin('client'),pin('server')

class TLSIPC(unittest.IsolatedAsyncioTestCase):
    async def test_real_mtls_two_boundaries_and_concurrency(self):
        with TLSFixture() as f,tempfile.TemporaryDirectory() as root:
            server,client,foreign,cp,sp=certificates(root);br,cap=BrokerTest().broker(f);srv=TLSBroker(br,server,cp);port=await srv.start()
            try:
                c=TLSBridgeClient(port,client,sp,cap)
                for other,device in [(TLSBridgeClient(port,foreign,sp,cap),'dev-a'),(TLSBridgeClient(port,client,sp,secrets.token_bytes(32)),'dev-a'),(TLSBridgeClient(port,client,b'x'*32,cap),'dev-a'),(c,'dev-b')]:
                    with self.assertRaises(PermissionError):await other.snapshot(device)
                with self.assertRaises(PermissionError):await c.request('proxy','dev-a',path='/api/v1/user')
                self.assertEqual(f.calls,[]);self.assertFalse((await c.snapshot('dev-a'))['data']['on'])
                f.mode='held';first=asyncio.create_task(c.command('dev-a','on',True));self.assertTrue(await asyncio.to_thread(f.posted.wait,2))
                with self.assertRaises(PermissionError):await asyncio.wait_for(c.command('dev-a','on',False),.7)
                f.release.set();self.assertTrue((await first)['data']['on']);self.assertEqual(len(f.posts),1)
                br.revoke()
                with self.assertRaises(PermissionError):await c.snapshot('dev-a')
            finally:await srv.stop()
if __name__=='__main__':unittest.main(verbosity=2)
