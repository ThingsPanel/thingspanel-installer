import asyncio,sys,os,socket,ssl,json,secrets,hashlib,tempfile,unittest,subprocess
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

class ExactLauncher(unittest.IsolatedAsyncioTestCase):
    async def test_exact_packaged_launcher_scope_recreation_and_failure(self):
        with TLSFixture() as f,tempfile.TemporaryDirectory(dir=str(Path(__file__).resolve().parent.parent)) as tmp:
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
            from launch_review import command
            # Check exact generated role mount boundaries, no bridge upstream
            # credential or broker config, no fallback, no persistent state in /tmp.
            cmd=command('bridge',vfile);self.assertNotIn(up,cmd);self.assertNotIn(bfile,cmd);self.assertNotIn(str(root/'server.key'),cmd);self.assertNotIn('--unshare-user-try',cmd)
            self.assertIn('--unshare-pid',cmd);self.assertIn('--unshare-ipc',cmd);self.assertIn('--cap-drop',cmd)
            with self.assertRaises(ValueError):command('bridge',bfile)
            wrong=dict(bridge,state_directory='/tmp');bad=private(root/'bad.json',json.dumps(wrong));failed=await asyncio.create_subprocess_exec(sys.executable,'launch_review.py','bridge',bad,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
            out,err=await failed.communicate();self.assertNotEqual(failed.returncode,0);self.assertNotIn(b'bridge ready',out)
            with self.assertRaises(OSError):await asyncio.open_connection('127.0.0.1',hap)
            # Negative launch is verified before the live test; no socket or state.
            self.assertFalse(list(state.iterdir()))
            # Inspect the exact generated sandbox mounts with a synthetic probe,
            # but do not replace the shipped entry in the real launch test.
            probe=cmd[:cmd.index('--')+1]+[sys.executable,'-c',"import os,sys; assert os.getuid()==65534; assert not os.path.exists(sys.argv[1]); assert not os.path.exists(sys.argv[2]); assert not os.path.exists('/workspace/shared'); assert int(next(x.split()[1] for x in open('/proc/self/status') if x.startswith('CapEff:')),16)==0",up,str(root/'server.key')]
            result=subprocess.run(probe,capture_output=True,text=True)
            if result.returncode:
                # Report bounded fixed categories; do not print commands or fixture paths.
                err=result.stderr.lower()
                reason=next((tag for tag,needle in [('namespace-policy-denied','operation not permitted'),('permission-denied','permission denied'),('namespace-unavailable','no permissions'),('missing-runtime','no such file'),('assertion-failed','assertionerror')] if needle in err),'other')
                self.fail('exact launcher probe: '+reason)
            # Missing role file fails before starting; never launch without it.
            absence=dict(bridge,tls_key=str(root/'missing.key'));bad2=private(root/'missing.json',json.dumps(absence));failed=await asyncio.create_subprocess_exec(sys.executable,'launch_review.py','bridge',bad2,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
            out,err=await failed.communicate();self.assertNotEqual(failed.returncode,0);self.assertNotIn(b'bridge ready',out)
            with self.assertRaises(OSError):await asyncio.open_connection('127.0.0.1',hap)

            async def start(role,config):
                proc=await asyncio.create_subprocess_exec(sys.executable,'launch_review.py',role,config,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,env={'PATH':os.environ['PATH'],'PYTHONUNBUFFERED':'1'});procs.append(proc)
                ready=await asyncio.wait_for(proc.stdout.readline(),5);self.assertTrue(ready.startswith((role+' ready').encode()),'runtime failed to start: '+(await proc.stderr.read()).decode() if not ready else 'runtime failed to start');self.assertNotIn(f.key.encode(),ready);return proc,ready.decode().strip().split()[-1]
            async def stop(proc):
                if proc.returncode is None:proc.terminate()
                await asyncio.wait_for(proc.wait(),5);self.assertIn(proc.returncode,(0,-15,143,-9,137));await asyncio.sleep(.15)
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
