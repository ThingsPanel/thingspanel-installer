"""HAP runtime adapter for review-only scoped TLS IPC. No network I/O in the
synchronous HAP getter/validation path. Deferred write results use HAP-python's
existing response.task facility; never acknowledge without a fresh observation.
"""
import asyncio,time,json
from http import HTTPStatus
from pyhap.hap_handler import HAPServerHandler
from pyhap.hap_protocol import HAPServerProtocol
from pyhap.hap_server import HAPServer
from pyhap.const import HAP_SERVER_STATUS as Status
from bridge import GuardedDriver,valid

class CachedSource:
    async_only=True
    def __init__(self,client,bindings):
        self.client=client;self.bindings={b.device:b for b in bindings};self.cache={};self.revoked=False;self.locks={b.device:asyncio.Lock() for b in bindings}
    def authorized(self,b):return not self.revoked and self.bindings.get(b.device)==b
    def read(self,b):
        if not self.authorized(b):raise PermissionError('scope denied')
        return self.cache[b.device]
    def invalidate(self):self.revoked=True;self.cache.clear()
    async def refresh(self,b):
        if not self.authorized(b):raise PermissionError('scope denied')
        new=await self.client.snapshot(b.device)
        if not self.authorized(b):raise PermissionError('scope revoked')
        self.cache[b.device]=new;return new
    async def execute(self,b,field,value):
        if not self.authorized(b):raise PermissionError('scope denied')
        new=await self.client.command(b.device,field,value)
        if not self.authorized(b):raise PermissionError('scope revoked')
        self.cache[b.device]=new;return new
    async def poll(self,accessories,interval=2):
        while not self.revoked:
            await asyncio.sleep(interval)
            if self.revoked:break
            for acc in accessories:
                try:
                    lock=self.locks[acc.binding.device]
                    if lock.locked():continue
                    async with lock:acc.apply(await self.refresh(acc.binding))
                except Exception:acc.online=False

class DeferredHandler(HAPServerHandler):
    def handle_set_characteristics(self):
        if not self.is_encrypted:
            self.send_response(HTTPStatus.UNAUTHORIZED);return
        if not self.request_body or len(self.request_body)>16384:
            self.send_response(HTTPStatus.BAD_REQUEST);return
        query=json.loads(self.request_body)
        if type(query) is not dict:
            self.send_response(HTTPStatus.BAD_REQUEST);return
        driver=self.accessory_handler;result=driver._validate_characteristics(query,self.client_address)
        if isinstance(result,dict):
            self.send_response(HTTPStatus.MULTI_STATUS);self.send_header('Content-Type',self.JSON_RESPONSE_TYPE);self.end_response(json.dumps(result).encode());return
        acc,field,value=result
        if acc is None or not driver._async_only(acc):return super().handle_set_characteristics()
        q=query['characteristics']
        response=self.response
        self.send_response(HTTPStatus.MULTI_STATUS);self.send_header('Content-Type', self.JSON_RESPONSE_TYPE)
        async def work():
            success=False
            if acc.binding.writable and acc.available and field in ('on','brightness') and valid(field,value):
                try:
                    lock=acc.source.locks[acc.binding.device]
                    # Poll and command result must not race on the same sequence.
                    # No command backlog: if polling/writing is already active,
                    # fail closed instead of executing an old requested value.
                    if not lock.locked():
                        async with lock:
                            before=acc.seq
                            async with asyncio.timeout(7):new=await acc.source.execute(acc.binding,field,value)
                            if driver._paired_session(self.client_address) and acc.source.authorized(acc.binding):
                                success=acc.apply(new) and acc.seq>before and acc.snapshot.get(field)==value
                except Exception:acc.online=False
            if success:
                response.status_code=204;response.reason='No Content';response.headers=[];return b''
            return json.dumps(driver._failure(q)).encode()
        response.task=asyncio.create_task(work())

class DeferredProtocol(HAPServerProtocol):
    def connection_made(self,transport):
        super().connection_made(transport);self.handler=DeferredHandler(self.accessory_driver,self.peername)

class DeferredServer(HAPServer):
    async def async_start(self,loop):
        self.loop=loop
        self.server=await loop.create_server(lambda:DeferredProtocol(loop,self.connections,self.accessory_handler),*self._addr_port)
        self.async_cleanup_connections()

class DeferredDriver(GuardedDriver):
    def __init__(self,**kwargs):
        super().__init__(**kwargs);self.http_server=DeferredServer(self.http_server._addr_port,self)
