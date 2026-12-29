import asyncio,tempfile,unittest,socket,secrets
from test_tp_broker import TLSFixture,BrokerTest
from test_tls_ipc import certificates
from tls_ipc import TLSBroker,TLSBridgeClient
from async_bridge import CachedSource,DeferredDriver
from bridge import Binding,build
from pair_setup_fixture import FixtureEnrollment
from hap_client import LightClient

class FullChain(unittest.IsolatedAsyncioTestCase):
    async def test_encrypted_hap_mtls_broker_and_tls_backend_fixture(self):
        with TLSFixture() as f,tempfile.TemporaryDirectory() as root,tempfile.TemporaryDirectory() as state:
            server,client,_,cp,sp=certificates(root);br,cap=BrokerTest().broker(f);srv=TLSBroker(br,server,cp);ipcport=await srv.start()
            c=TLSBridgeClient(ipcport,client,sp,cap);binding=Binding(2,'tenant-a','dev-a','Lab switch','switch',True);source=CachedSource(c,[binding]);await source.refresh(binding)
            with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            driver=DeferredDriver(address='127.0.0.1',listen_address='127.0.0.1',port=port,persist_file=state+'/state',loop=asyncio.get_running_loop());driver.safe_mode=True
            bridge=build(driver,'tenant-a',[binding],source);acc=bridge.accessories[2];iid=acc.iid_manager.get_iid(acc.fields['on']);driver.aio_stop_event=asyncio.Event();await driver.http_server.async_start(driver.loop);controller=None
            try:
                driver.open_fixture_enrollment();pair=await FixtureEnrollment(expected_id=driver.state.mac,port=port).setup(driver.state.pincode.decode());controller=LightClient(pair,['127.0.0.1'],laboratory=True);p=controller.pairing
                await p.list_accessories_and_characteristics();self.assertFalse((await p.get_characteristics([(2,iid)]))[(2,iid)]['value'])
                f.mode='held';first=asyncio.create_task(p.put_characteristics([(2,iid,True)]));self.assertTrue(await asyncio.to_thread(f.posted.wait,2))
                # Event loop is alive and characteristic retains old verified state
                # while physical-command receipt is blocked, with no optimistic write.
                await asyncio.wait_for(asyncio.sleep(.01),.2);self.assertFalse(acc.read('on'));self.assertFalse(first.done())
                f.release.set();self.assertEqual(await first,{});self.assertTrue((await p.get_characteristics([(2,iid)]))[(2,iid)]['value']);self.assertEqual(len(f.posts),1)
                f.mode='stale';reply=await p.put_characteristics([(2,iid,True)]);self.assertNotEqual(reply[(2,iid)]['status'],0);self.assertEqual(len(f.posts),2)
                br.revoke();reply=await p.put_characteristics([(2,iid,False)]);self.assertNotEqual(reply[(2,iid)]['status'],0);self.assertEqual(len(f.posts),2)
            finally:
                if controller:await controller.close()
                driver.aio_stop_event.set();driver.http_server.async_stop();await asyncio.sleep(.1);await srv.stop()
if __name__=='__main__':unittest.main(verbosity=2)
