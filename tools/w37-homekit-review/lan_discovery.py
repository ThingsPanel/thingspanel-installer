"""Explicit single-interface HAP discovery, no wildcard/public advertisement.
The operator must configure firewall/LAN admission outside this service.
"""
import asyncio,ipaddress,time,hashlib,json
from zeroconf import IPVersion,ServiceInfo
from zeroconf.asyncio import AsyncZeroconf
from pyhap.accessory_driver import AccessoryMDNSServiceInfo

_PRIVATE=[ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]

def lan_address(value):
    if type(value) is not str:raise ValueError('explicit LAN IPv4 required')
    addr=ipaddress.IPv4Address(value)
    if not any(addr in n for n in _PRIVATE):raise ValueError('RFC1918 LAN address required')
    return str(addr)

def update_configuration(driver,bindings):
    # HAP-python excludes characteristic values (including the display name).
    # Names are presentation only, but clients need new configuration to refetch.
    names=sorted((b.aid,b.name) for b in bindings)
    layout=hashlib.sha512(json.dumps([driver.accessories_hash,names],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    if driver.state.set_accessories_hash(layout):driver.persist()

class LocalAdvertisement:
    def __init__(self,driver,address,*,laboratory=False):
        self.driver=driver
        self.address=address if laboratory and address=='127.0.0.1' else lan_address(address)
        if driver.state.addresses!=[self.address] or driver.http_server._addr_port[0]!=self.address:raise ValueError('exact matching bind and advertisement required')
        self.zc=None;self.service=None;self.last=None;self.lock=asyncio.Lock()
    def _info(self):
        d=self.driver
        info=AccessoryMDNSServiceInfo(d.accessory,d.state,None)
        # The stock advertisement uses unpaired regardless of our owner window.
        # Expired/not armed must never advertise as available for enrollment.
        allowed=not d.state.paired and not d.enrollment_consumed and time.monotonic()<d.enrollment_deadline
        props=dict(info.properties);props[b'sf']=b'1' if allowed else b'0'
        return ServiceInfo(info.type,info.name,server=info.server,port=info.port,weight=0,priority=0,properties=props,parsed_addresses=[self.address])
    async def start(self):
        self.zc=AsyncZeroconf(interfaces=[self.address],ip_version=IPVersion.V4Only)
        try:
            self.service=self._info();await self.zc.async_register_service(self.service,cooperating_responders=False)
            self.last=dict(self.service.properties)
        except BaseException:
            await self.zc.async_close();self.zc=None;raise
    async def refresh(self):
        async with self.lock:
            if self.zc is None:return
            info=self._info();props=dict(info.properties)
            if props==self.last:return
            await self.zc.async_update_service(info);self.last=props;self.service=info
    async def run(self):
        while True:
            await asyncio.sleep(.25)
            await self.refresh()
    async def stop(self):
        async with self.lock:
            if self.zc is None:return
            try:await self.zc.async_unregister_service(self.service)
            finally:await self.zc.async_close();self.zc=None
