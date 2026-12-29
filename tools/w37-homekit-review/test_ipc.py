import asyncio,os,pathlib,secrets,tempfile,unittest
from ipc import ReviewIPCServer,ReviewIPCClient
from test_tp_broker import TLSFixture,BrokerTest

class IPC(unittest.IsolatedAsyncioTestCase):
    async def test_real_socket_tls_concurrent_revoke(self):
        with TLSFixture() as f,tempfile.TemporaryDirectory() as directory:
            br,cap=BrokerTest().broker(f);path=pathlib.Path(directory)/'bridge.sock'
            srv=ReviewIPCServer(br,path,os.getuid());await srv.start()
            try:
                client=ReviewIPCClient(path,cap)
                with self.assertRaises(PermissionError):await ReviewIPCClient(path,secrets.token_bytes(32)).snapshot('dev-a')
                with self.assertRaises(PermissionError):await client.snapshot('dev-b')
                with self.assertRaises(PermissionError):await client.request('proxy','dev-a',path='/api/v1/user')
                self.assertEqual(f.calls,[])
                self.assertFalse((await client.snapshot('dev-a'))['data']['on'])
                f.mode='held';first=asyncio.create_task(client.command('dev-a','on',True))
                self.assertTrue(await asyncio.to_thread(f.posted.wait,2))
                # A held upstream write does not block event loop or permit concurrent write.
                with self.assertRaises(PermissionError):await asyncio.wait_for(client.command('dev-a','on',False),.5)
                f.release.set();self.assertTrue((await first)['data']['on']);self.assertEqual(len(f.posts),1)
                br.revoke()
                with self.assertRaises(PermissionError):await client.snapshot('dev-a')
                self.assertEqual(path.stat().st_mode&0o777,0o600)
            finally:await srv.stop()
if __name__=='__main__':unittest.main(verbosity=2)
