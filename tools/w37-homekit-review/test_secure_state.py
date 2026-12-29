import asyncio,os,pathlib,secrets,tempfile,unittest,uuid
from dataclasses import replace
from cryptography.exceptions import InvalidTag
from bridge import Binding,GuardedDriver,build
from secure_state import ScopedEncoder,state_path
from test_bridge import Source
from pair_setup_fixture import FixtureEnrollment
from hap_client import LightClient
from socket import socket

class SecureState(unittest.IsolatedAsyncioTestCase):
    async def test_encrypted_restart_rename_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            b=Binding(3,'tenant-a','light','Lamp','light',True)
            key=secrets.token_bytes(32);source=Source()
            with socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
            def driver(bindings,tenant='tenant-a',master=key,bridge_id='lab-one'):
                d=GuardedDriver(address='127.0.0.1',listen_address='127.0.0.1',port=port,persist_file=state_path(tmp),encoder=ScopedEncoder(master,tenant,bridge_id,bindings),loop=asyncio.get_running_loop())
                d.safe_mode=True
                view=build(d,tenant,bindings,source)
                return d,view
            async def start(d):
                d.aio_stop_event=asyncio.Event(); await d.http_server.async_start(d.loop)
            async def stop(d):
                d.aio_stop_event.set();d.http_server.async_stop();await asyncio.sleep(.2)
            d,v=driver([b]);await start(d)
            client=None
            try:
                d.open_fixture_enrollment()
                record=await FixtureEnrollment(expected_id=d.state.mac,port=port).setup(d.state.pincode.decode())
                client=LightClient(record,['127.0.0.1'],laboratory=True)
                self.assertEqual(await client.read(3),{'on':False,'brightness':20})
                old_iid=v.accessories[3].iid_manager.get_iid(v.accessories[3].fields['on'])
                raw=pathlib.Path(state_path(tmp)).read_text()
                self.assertNotIn(str(uuid.UUID(record['iOSPairingId'])),raw)
                self.assertNotIn(d.state.private_key.private_bytes_raw().hex(),raw)
                self.assertEqual(pathlib.Path(state_path(tmp)).stat().st_mode&0o077,0)
                await client.close();client=None
            finally:await stop(d)
            renamed=replace(b,name='Renamed Lamp')
            for kw in [{'master':secrets.token_bytes(32)},{'bridge_id':'different'}]:
                with self.assertRaises(InvalidTag):driver([renamed],**kw)
            source.values['other-light']={'on':False,'brightness':20};source.seq['other-light']=0
            with self.assertRaises(InvalidTag):driver([replace(renamed,device='other-light')])
            d,v=driver([renamed]);await start(d)
            try:
                self.assertTrue(d.state.paired)
                self.assertEqual(v.accessories[3].iid_manager.get_iid(v.accessories[3].fields['on']),old_iid)
                client=LightClient(record,['127.0.0.1'],laboratory=True)
                self.assertEqual(await client.read(3),{'on':False,'brightness':20})
                self.assertEqual(await client.set_light_for_lab(3,field='on',value=True),{'on':True,'brightness':20})
            finally:
                if client:await client.close()
                await stop(d)
            # tamper after clean stop must not silently re-pair or generate new identity.
            path=pathlib.Path(state_path(tmp));x=bytearray(path.read_bytes());x[len(x)-10]^=1;path.write_bytes(x)
            with self.assertRaises(Exception):driver([renamed])
    def test_insecure_location_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.chmod(tmp,0o755)
            with self.assertRaises(PermissionError): state_path(tmp)
            os.chmod(tmp,0o700);p=pathlib.Path(tmp)/'bridge-state.json';p.symlink_to('/dev/null')
            with self.assertRaises(PermissionError):state_path(tmp)

if __name__=='__main__':
    import logging;logging.disable(logging.CRITICAL);unittest.main(verbosity=2)
