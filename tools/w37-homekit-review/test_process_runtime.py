import asyncio,sys,os,socket,ssl,json,secrets,hashlib,tempfile,unittest
from pathlib import Path
from test_tp_broker import TLSFixture
from test_tls_ipc import certificates
from hap_client import LightClient
from pair_setup_fixture import FixtureEnrollment

def private(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as f:f.write(data if isinstance(data,bytes) else data.encode())
    return str(path)
def freeport():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]

class ProcessRuntime(unittest.IsolatedAsyncioTestCase):
    async def test_separate_processes_no_upstream_secret_in_bridge_and_restart(self):
        with TLSFixture() as f,tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);certificates(root);state=root/'state';state.mkdir(mode=0o700)
            cap=private(root/'cap',secrets.token_hex(32));key=private(root/'master',secrets.token_hex(32));up=private(root/'upstream',f.key);pin_code=private(root/'code','348-19-527');port=freeport();hap=freeport()
            def pin(name):return hashlib.sha256(ssl.PEM_cert_to_DER_cert((root/(name+'.pem')).read_text())).hexdigest()
            def tls(name):return {'tls_ca':str(root/'ca.pem'),'tls_cert':str(root/(name+'.pem')),'tls_key':str(root/(name+'.key'))}
            b={'aid':2,'tenant':'tenant-a','device':'dev-a','name':'Lab switch','kind':'switch','writable':True}
            broker={'tenant':'tenant-a','scopes':[{'binding':b,'points':[{'remote_key':'power','field':'on'}],'commands':[{'field':'on','identify':'set_power','argument':'on'}]}],'upstream_origin':f.url,'upstream_ca':str(f.cert),'upstream_key_file':up,'capability_file':cap,'client_pin':pin('client'),'ipc_port':port,**tls('server')}
            bridge={'tenant':'tenant-a','bridge_id':'lab-bridge','bindings':[b],'state_directory':str(state),'state_key_file':key,'capability_file':cap,'server_pin':pin('server'),'ipc_port':port,'hap_port':hap,'enrollment_code_file':pin_code,**tls('client')}
            self.assertNotIn(up,json.dumps(bridge));self.assertNotIn(f.key,json.dumps(bridge))
            bfile=private(root/'broker.json',json.dumps(broker));vfile=private(root/'bridge.json',json.dumps(bridge))
            procs=[]
            async def start(role,config):
                proc=await asyncio.create_subprocess_exec(sys.executable,'review_runtime.py',role,config,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,env={'PATH':os.environ['PATH'],'PYTHONUNBUFFERED':'1'});procs.append(proc)
                ready=await asyncio.wait_for(proc.stdout.readline(),5);self.assertTrue(ready.startswith((role+' ready').encode()),'runtime failed to start');self.assertNotIn(f.key.encode(),ready);return proc,ready.decode().strip().split()[-1]
            async def stop(proc):
                if proc.returncode is None:proc.terminate()
                await asyncio.wait_for(proc.wait(),5);self.assertEqual(proc.returncode,0)
                self.assertNotIn(f.key.encode(),await proc.stderr.read())
            c=None
            try:
                bp,_=await start('broker',bfile);vp,mac=await start('bridge',vfile)
                pair=await FixtureEnrollment(expected_id=mac,port=hap).setup(Path(pin_code).read_text());c=LightClient(pair,['127.0.0.1'],laboratory=True);p=c.pairing
                ac=await p.list_accessories_and_characteristics();service=next(s for a in ac if a['aid']==2 for s in a['services'] if s['type'].upper()=='00000049-0000-1000-8000-0026BB765291');iid=next(x['iid'] for x in service['characteristics'] if x['type'].upper()=='00000025-0000-1000-8000-0026BB765291')
                self.assertFalse((await p.get_characteristics([(2,iid)]))[(2,iid)]['value']);self.assertEqual(await p.put_characteristics([(2,iid,True)]),{});self.assertEqual(len(f.posts),1)
                await c.close();c=None;await stop(vp)
                # Restart using exact key and same binding but different display name; no pairing code.
                bridge['bindings']=[dict(b,name='Renamed switch')];bridge['enrollment_code_file']=None;v2=private(root/'bridge2.json',json.dumps(bridge));vp,mac2=await start('bridge',v2);self.assertEqual(mac,mac2)
                c=LightClient(pair,['127.0.0.1'],laboratory=True);p=c.pairing;self.assertTrue((await p.get_characteristics([(2,iid)]))[(2,iid)]['value']);self.assertEqual(await p.put_characteristics([(2,iid,False)]),{});self.assertEqual(len(f.posts),2)
                await stop(bp)
                denied=await p.put_characteristics([(2,iid,True)]);self.assertNotEqual(denied[(2,iid)]['status'],0);self.assertEqual(len(f.posts),2)
                await c.close();c=None;await stop(vp)
            finally:
                if c:await c.close()
                for proc in procs:
                    if proc.returncode is None:proc.kill();await proc.wait()
if __name__=='__main__':unittest.main(verbosity=2)
