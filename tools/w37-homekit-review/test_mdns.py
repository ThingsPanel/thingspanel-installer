"""Isolated loopback network interface, independent DNS-SD browser.
Not a second physical LAN client, only proves actual multicast/protocol on available loopback.
"""
import asyncio,logging,os,secrets,socket,tempfile,unittest
from zeroconf import IPVersion,ServiceBrowser,Zeroconf
from zeroconf.asyncio import AsyncZeroconf
from pyhap.accessory_driver import AccessoryMDNSServiceInfo
from bridge import GuardedDriver,Binding,build
from test_bridge import Source
from secure_state import ScopedEncoder,state_path
from pair_setup_fixture import FixtureEnrollment
from hap_client import LightClient

class LocalMDNS(unittest.IsolatedAsyncioTestCase):
    async def test_actual_discovery_if_environment_supports(self):
        with tempfile.TemporaryDirectory() as tmp:
            with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
            b=Binding(3,'tenant-a','light','Lamp','light',True)
            d=GuardedDriver(address='127.0.0.1',listen_address='127.0.0.1',advertised_address='127.0.0.1',port=port,persist_file=state_path(tmp),encoder=ScopedEncoder(secrets.token_bytes(32),'tenant-a','fixture',[b]),loop=asyncio.get_running_loop())
            d.safe_mode=True;view=build(d,'tenant-a',[b],Source())
            d.aio_stop_event=asyncio.Event();await d.http_server.async_start(d.loop)
            svc=AccessoryMDNSServiceInfo(view,d.state,None)
            # Both zeroconf instances bind loopback explicitly; no advertisement to outside.
            advertiser=None;browser=None;client=None
            try:
                advertiser=AsyncZeroconf(interfaces=['127.0.0.1'],ip_version=IPVersion.V4Only)
                browser=AsyncZeroconf(interfaces=['127.0.0.1'],ip_version=IPVersion.V4Only)
                await advertiser.async_register_service(svc,cooperating_responders=False)
                info=await browser.async_get_service_info('_hap._tcp.local.',svc.name,timeout=4000)
                self.assertIsNotNone(info)
                self.assertEqual(info.port,port)
                self.assertIn('127.0.0.1',info.parsed_addresses())
                self.assertEqual(info.properties.get(b'id').decode(),d.state.mac)
                d.open_fixture_enrollment()
                record=await FixtureEnrollment(expected_id=info.properties[b'id'].decode(),port=info.port).setup(d.state.pincode.decode())
                client=LightClient(record,['127.0.0.1'],laboratory=True)
                self.assertEqual(await client.read(3),{'on':False,'brightness':20})
            finally:
                if client:await client.close()
                if browser:await browser.async_close()
                if advertiser:
                    try:await advertiser.async_unregister_service(svc)
                    finally:await advertiser.async_close()
                d.aio_stop_event.set();d.http_server.async_stop();await asyncio.sleep(.2)
if __name__=='__main__':
    logging.disable(logging.CRITICAL);unittest.main(verbosity=2)
