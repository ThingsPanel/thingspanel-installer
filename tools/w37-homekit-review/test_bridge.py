import asyncio
import logging
import pathlib
import socket
import tempfile
import time
import unittest
import sys
from pair_setup_fixture import FixtureEnrollment
from hap_client import LightClient
from bridge import Binding,build,GuardedDriver

class Source:
    def __init__(self):
        self.values={'switch':{'on':False},'light':{'on':False,'brightness':20},'temp':{'temperature':21.5},'humi':{'humidity':42.0}}
        self.seq={k:0 for k in self.values};self.revoked=set();self.calls=[];self.fail=False
    def authorized(self,b):return b.tenant=='tenant-a' and b.device in self.values and b.device not in self.revoked
    def read(self,b):
        if not self.authorized(b):raise PermissionError()
        self.seq[b.device]+=1
        return {'tenant':b.tenant,'device':b.device,'seq':self.seq[b.device],'observed':time.time(),'data':dict(self.values[b.device])}
    def command(self,b,f,v):
        if not self.authorized(b):raise PermissionError()
        self.calls.append((b.device,f,v))
        if not self.fail:self.values[b.device][f]=v
        return True

class Integration(unittest.IsolatedAsyncioTestCase):
    async def test_pair_encrypted_scope_notify_control_restart(self):
        source=Source()
        bindings=[Binding(2,'tenant-a','switch','Switch','switch',True),Binding(3,'tenant-a','light','Lamp','light',True),Binding(4,'tenant-a','temp','Room temperature','temperature'),Binding(5,'tenant-a','humi','Room humidity','humidity')]
        with tempfile.TemporaryDirectory() as tmp:
            path=tmp+'/bridge.state'
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            async def start():
                d=GuardedDriver(address='127.0.0.1',listen_address='127.0.0.1',port=port,persist_file=path,loop=asyncio.get_running_loop())
                d.safe_mode=True
                b=build(d,'tenant-a',bindings,source)
                d.aio_stop_event=asyncio.Event();await d.http_server.async_start(d.loop)
                return d,b
            async def stop(d):
                d.aio_stop_event.set();d.http_server.async_stop();await asyncio.sleep(.25)
            def iid(b,aid,field):return b.accessories[aid].iid_manager.get_iid(b.accessories[aid].fields[field])
            d,b=await start();client=None
            try:
                reader,writer=await asyncio.open_connection('127.0.0.1',port)
                writer.write(b'GET /accessories HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n');await writer.drain()
                first=await asyncio.wait_for(reader.read(1024),2);self.assertNotIn(b'200 OK',first)
                writer.close();await writer.wait_closed()
                d.open_fixture_enrollment()
                enrollment=FixtureEnrollment(expected_id=d.state.mac,port=port)
                pair=await enrollment.setup(d.state.pincode.decode())
                client=LightClient(pair,['127.0.0.1'],laboratory=True);p=client.pairing
                ac=await p.list_accessories_and_characteristics()
                self.assertEqual({x['aid'] for x in ac},{1,2,3,4,5})
                ip=iid(b,3,'on');ib=iid(b,3,'brightness');it=iid(b,4,'temperature');ih=iid(b,5,'humidity');sw=iid(b,2,'on')
                self.assertEqual((await client.read(3)),{'on':False,'brightness':20})
                self.assertEqual((await p.get_characteristics([(4,it)]))[(4,it)]['value'],21.5)
                self.assertEqual((await p.get_characteristics([(5,ih)]))[(5,ih)]['value'],42.0)
                self.assertEqual(await p.put_characteristics([(2,sw,True)]),{})
                self.assertEqual((await p.get_characteristics([(2,sw)]))[(2,sw)]['value'],True)
                events=asyncio.Queue()
                unsub=p.dispatcher_connect(lambda event:events.put_nowait(event))
                await p.subscribe([(3,ip)])
                source.values['light']['on']=True;b.accessories[3].pull()
                async with asyncio.timeout(6):
                    while True:
                        ev=await events.get()
                        if ev.get((3,ip),{}).get('value') in (True,1):break
                unsub()
                self.assertEqual(await client.set_light_for_lab(3,field='brightness',value=40),{'on':True,'brightness':40})
                self.assertEqual(source.calls,[('switch','on',True),('light','brightness',40)])
                source.fail=True
                refused=await p.put_characteristics([(3,ib,90)])
                self.assertNotEqual(refused.get((3,ib),{}).get('status',0),0)
                self.assertEqual((await client.read(3))['brightness'],40)
                source.fail=False
                count=len(source.calls)
                denied=await p.put_characteristics([(4,it,25)])
                self.assertNotEqual(denied.get((4,it),{}).get('status',0),0)
                denied=await p.put_characteristics([(3,ib,145)])
                self.assertNotEqual(denied.get((3,ib),{}).get('status',0),0)
                unknown=d.set_characteristics({'characteristics':[{'aid':999,'iid':1,'value':True}]},('127.0.0.1',1));self.assertNotEqual(unknown['characteristics'][0]['status'],0)
                self.assertEqual(len(source.calls),count)
                old=source.read(bindings[1]);old['tenant']='tenant-b';self.assertFalse(b.accessories[3].apply(old))
                old=source.read(bindings[1]);old['observed']=time.time()-120;self.assertFalse(b.accessories[3].apply(old))
                b.accessories[3].observed=time.time()-31
                denied=await p.put_characteristics([(3,ib,21)]);self.assertNotEqual(denied.get((3,ib),{}).get('status',0),0)
                self.assertEqual(len(source.calls),count)
                b.accessories[3].pull()
                source.revoked.add('light')
                denied=await p.put_characteristics([(3,ib,12)]);self.assertNotEqual(denied.get((3,ib),{}).get('status',0),0)
                denied=await p.get_characteristics([(3,ib)]);self.assertNotEqual(denied[(3,ib)].get('status',0),0)
                source.revoked.clear()
                # No manual persist: the server must commit pairing before M6.
                self.assertEqual(pathlib.Path(path).stat().st_mode&0o077,0)
                await client.close();client=None;await stop(d)
                d,b=await start()
                self.assertTrue(d.state.paired);self.assertEqual((ip,ib,it),(iid(b,3,'on'),iid(b,3,'brightness'),iid(b,4,'temperature')))
                client=LightClient(pair,['127.0.0.1'],laboratory=True)
                self.assertEqual(await client.read(3),{'on':True,'brightness':40})
                self.assertEqual(await client.set_light_for_lab(3,field='on',value=False),{'on':False,'brightness':40})
                import uuid
                d.unpair(uuid.UUID(pair['iOSPairingId']))
                self.assertFalse(d.state.paired)
                with self.assertRaises(Exception):
                    await asyncio.wait_for(client.read(3),timeout=2)
            finally:
                if client is not None:await client.close()
                await stop(d)
    def test_allowlist_rejects_mixed_tenants_and_duplicate_ids(self):
        # No HAP server created; validation must precede bridge startup.
        with tempfile.TemporaryDirectory() as tmp:
            async def check():
                d=GuardedDriver(address='127.0.0.1',listen_address='127.0.0.1',port=51245,persist_file=tmp+'/unused',loop=asyncio.get_running_loop())
                b=Binding(2,'tenant-a','light','Lamp','light',True)
                for items in [[b,b],[Binding(2,'tenant-b','light','Other','light',True)],[Binding(4,'tenant-a','temp','Temp','temperature',True)]]:
                    with self.assertRaises(ValueError):build(d,'tenant-a',items,Source())
            asyncio.run(check())
if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    unittest.main(verbosity=2)
