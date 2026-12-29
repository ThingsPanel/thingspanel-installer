"""Independent disposable network-namespace controller, never ship with runtime."""
import asyncio,json,sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from zeroconf import IPVersion,ServiceBrowser,Zeroconf,ServiceListener
from aiohomekit.controller.ip.controller import IpController
from aiohomekit.controller.ip.discovery import IpDiscovery
from aiohomekit.characteristic_cache import CharacteristicCacheMemory
from aiohomekit.zeroconf import HomeKitService
from aiohomekit.model.categories import Categories
from aiohomekit.model.feature_flags import FeatureFlags
from aiohomekit.model.status_flags import StatusFlags
from hap_client import LightClient,validate_pairing
from test_process_runtime import private

class Listener(ServiceListener):
    def __init__(self):self.names=set()
    def add_service(self,z,t,n):self.names.add(n)
    def update_service(self,z,t,n):self.names.add(n)
    def remove_service(self,z,t,n):self.names.discard(n)

def browse():
    z=Zeroconf(interfaces=['192.168.231.2'],ip_version=IPVersion.V4Only);listener=Listener();b=ServiceBrowser(z,'_hap._tcp.local.',listener)
    import time
    try:
        expires=time.monotonic()+12
        while time.monotonic()<expires:
            for name in list(listener.names):
                i=z.get_service_info('_hap._tcp.local.',name,timeout=600)
                if i and i.parsed_addresses()==['192.168.231.1'] and i.port==51877:return i
            time.sleep(.2)
        raise RuntimeError('isolated LAN DNS-SD not found')
    finally:b.cancel();z.close()

async def main(mode,record):
    i=await asyncio.to_thread(browse);mac=i.properties[b'id'].decode();version=int(i.properties[b'c#']);addr='192.168.231.1'
    if mode=='pair':
        assert i.properties[b'sf']==b'1'
        d=IpDiscovery(IpController(CharacteristicCacheMemory(),None),HomeKitService(name='fixture',id=mac,model='fixture',feature_flags=FeatureFlags(0),status_flags=StatusFlags.UNPAIRED,config_num=version,state_num=1,category=Categories.BRIDGE,protocol_version='1.0',type='_hap._tcp.local.',address=addr,addresses=[addr],port=i.port))
        p=None
        try:
            finish=await d.async_start_pairing('fixture');p=await finish('348-19-527');rec=dict(p.pairing_data);rec.pop('AccessoryIPs',None);assert rec['AccessoryPairingID'].lower()==mac.lower();private(Path(record),json.dumps({'record':validate_pairing(rec,[addr]),'version':version}))
        finally:
            if p:await p.close()
            await d.close()
    else:
        old=json.loads(Path(record).read_text());rec=old['record'];assert rec['AccessoryPairingID'].lower()==mac.lower() and i.properties[b'sf']==b'0' and version>old['version']
    client=LightClient(rec,[addr]);p=client.pairing
    try:
        ac=await p.list_accessories_and_characteristics();service=next(s for a in ac if a['aid']==2 for s in a['services'] if s['type'].upper()=='00000049-0000-1000-8000-0026BB765291');iid=next(x['iid'] for x in service['characteristics'] if x['type'].upper()=='00000025-0000-1000-8000-0026BB765291')
        if mode=='revoked':
            denied=await p.put_characteristics([(2,iid,True)]);assert denied[(2,iid)]['status']!=0;return
        old=mode=='restart';assert (await p.get_characteristics([(2,iid)]))[(2,iid)]['value'] is old
        assert await p.put_characteristics([(2,iid,not old)])=={}
        assert (await p.get_characteristics([(2,iid)]))[(2,iid)]['value'] is (not old)
    finally:await client.close()

if __name__=='__main__':
    try:asyncio.run(main(sys.argv[1],sys.argv[2]))
    except Exception as e:print('isolated LAN client failed: '+type(e).__name__,file=sys.stderr);raise SystemExit(1)
