"""Independent mDNS cache observes closed pairing window, actual pair and rename.
Loopback intentionally used by this fixture; physical LAN is a separate gate.
"""
import asyncio,socket,tempfile,secrets,unittest
from zeroconf import IPVersion
from zeroconf.asyncio import AsyncZeroconf
from lan_discovery import LocalAdvertisement,lan_address,update_configuration
from async_bridge import DeferredDriver
from bridge import Binding,build
from test_bridge import Source
from secure_state import ScopedEncoder,state_path
from pair_setup_fixture import FixtureEnrollment
from hap_client import LightClient

class DiscoveryTest(unittest.IsolatedAsyncioTestCase):
    def test_reject_wildcard_public_other_interfaces(self):
        for addr in (None, '0.0.0.0','127.0.0.1','169.254.1.2','8.8.8.8','100.64.0.1','224.0.0.251','::1','10.0.0.1/24'):
            with self.assertRaises(ValueError):lan_address(addr)
        self.assertEqual(lan_address('192.168.3.7'),'192.168.3.7')
    async def test_gate_pair_and_restart_advertisement(self):
        with tempfile.TemporaryDirectory() as state:
            with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
            key=secrets.token_bytes(32);pin='348-19-527';bc=AsyncZeroconf(interfaces=['127.0.0.1'],ip_version=IPVersion.V4Only);c=None
            async def start(name):
                b=Binding(3,'tenant-a','light',name,'light',True)
                d=DeferredDriver(address='127.0.0.1',listen_address='127.0.0.1',advertised_address='127.0.0.1',port=port,persist_file=state_path(state),encoder=ScopedEncoder(key,'tenant-a','fixture',[b]),loop=asyncio.get_running_loop())
                d.safe_mode=True;build(d,'tenant-a',[b],Source());d.state.pincode=pin.encode();
                update_configuration(d,[b])
                d.aio_stop_event=asyncio.Event();await d.http_server.async_start(d.loop);ad=LocalAdvertisement(d,'127.0.0.1',laboratory=True);await ad.start();return d,ad
            async def stop(d,ad):
                await ad.stop();d.aio_stop_event.set();d.http_server.async_stop();await d.http_server.server.wait_closed()
            async def observe(ad,expected):
                for _ in range(12):
                    # New independent browser cache for each explicit query.
                    observer=AsyncZeroconf(interfaces=['127.0.0.1'],ip_version=IPVersion.V4Only)
                    try:info=await observer.async_get_service_info('_hap._tcp.local.',ad.service.name,timeout=900)
                    finally:await observer.async_close()
                    if info and info.properties.get(b'sf')==expected:return info
                    await asyncio.sleep(.15)
                self.fail('expected scoped advertisement not observed')
            d,ad=await start('Lamp')
            try:
                info=await observe(ad,b'0');mac=d.state.mac;v=int(info.properties[b'c#']);self.assertEqual(info.port,port)
                d.open_fixture_enrollment(.4);await ad.refresh();self.assertEqual(ad.service.properties[b'sf'],b'1');await asyncio.sleep(.5);await ad.refresh();await observe(ad,b'0')
                # Owner explicitly opens new fixture window before pairing.
                d.open_fixture_enrollment(20);await ad.refresh();await observe(ad,b'1')
                rec=await FixtureEnrollment(expected_id=mac,port=port).setup(pin);c=LightClient(rec,['127.0.0.1'],laboratory=True);self.assertFalse((await c.read(3))['on']);await ad.refresh();await observe(ad,b'0')
                await c.close();c=None
            finally:await stop(d,ad)
            d,ad=await start('Renamed lamp')
            try:
                info=await observe(ad,b'0');self.assertEqual(info.properties[b'id'].decode(),mac);self.assertGreater(int(info.properties[b'c#']),v)
                c=LightClient(rec,['127.0.0.1'],laboratory=True);self.assertFalse((await c.read(3))['on'])
            finally:
                if c:await c.close()
                await stop(d,ad);await bc.async_close()
if __name__=='__main__':unittest.main(verbosity=2)
