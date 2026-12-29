import unittest,hashlib,asyncio,socket,tempfile
from unittest.mock import patch
from aiohomekit.crypto.srp import SrpClient
from pyhap.hsrp import Server
from pyhap.params import get_srp_context
from srp_compat import verifier
from async_bridge import DeferredDriver
from bridge import Binding,build
from test_bridge import Source
from pair_setup_fixture import FixtureEnrollment
from hap_client import LightClient

PIN='348-19-527';SALT=bytes(range(16));A=76;B=177
class Width(unittest.IsolatedAsyncioTestCase):
    def test_reproduce_old_m4_failure_and_correct_fixed_width(self):
        with patch.object(SrpClient,'generate_private_key',return_value=A):c=SrpClient('Pair-Setup',PIN)
        legacy=Server(get_srp_context(3072,hashlib.sha512,16),b'Pair-Setup',PIN.encode(),s=SALT,b=B)
        c.set_salt(bytearray(SALT));c.set_server_public_key(legacy.B.to_bytes(384,'big'))
        self.assertEqual(c.get_session_key_bytes()[0],0)
        legacy.set_A(c.get_public_key_bytes());self.assertIsNone(legacy.verify(c.get_proof_bytes()))
        fixed=verifier(PIN.encode(),s=SALT,b=B);fixed.set_A(c.get_public_key_bytes());self.assertEqual(fixed.session_bytes(),c.get_session_key_bytes());self.assertEqual(len(fixed.session_bytes()),64)
        self.assertTrue(c.verify_servers_proof_bytes(fixed.verify(c.get_proof_bytes())))
        self.assertIsNone(fixed.verify(bytes(64)))
        for bad in (bytes(384),b'\x01',fixed.N.to_bytes(384,'big')):
            with self.assertRaises(ValueError):fixed.set_A(bad)
    async def test_real_hap_m4_and_m6_with_leading_zero_key(self):
        with tempfile.TemporaryDirectory() as t:
            with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
            d=DeferredDriver(address='127.0.0.1',listen_address='127.0.0.1',port=port,persist_file=t+'/state',pincode=PIN.encode(),loop=asyncio.get_running_loop());d.safe_mode=True
            v=build(d,'tenant-a',[Binding(3,'tenant-a','light','Lamp','light',True)],Source());d.aio_stop_event=asyncio.Event();await d.http_server.async_start(d.loop)
            c=None
            try:
                d.open_fixture_enrollment()
                # One exact known synthetic correct PIN and fixed test ephemerals;
                # never alter randomness in runtime, never retry a real pairing.
                with patch('srp_compat.verifier',side_effect=lambda pin:verifier(pin,s=SALT,b=B)),patch.object(SrpClient,'generate_private_key',return_value=A):
                    rec=await FixtureEnrollment(expected_id=d.state.mac,port=port).setup(PIN)
                c=LightClient(rec,['127.0.0.1'],laboratory=True);self.assertEqual(await c.read(3),{'on':False,'brightness':20})
            finally:
                if c:await c.close()
                d.aio_stop_event.set();d.http_server.async_stop()
if __name__=='__main__':unittest.main(verbosity=2)
