"""Local review-only TCP IPC, mutually authenticated TLS (no Unix socket needed).
Each side is provisioned with a different private key, pinned private CA and
bridge-specific scoped capability. Operator can revoke broker immediately.
"""
import asyncio,ssl,base64,hmac,hashlib
from ipc import receive,send,MAX

class TLSBroker:
    def __init__(self,broker,context,client_sha256):
        self.broker=broker;self.context=context;self.client_sha256=client_sha256;self._semaphore=asyncio.Semaphore(8)
        if context.verify_mode != ssl.CERT_REQUIRED or not isinstance(client_sha256,bytes) or len(client_sha256)!=32:raise ValueError('client CA and exact leaf pin required')
    async def start(self,port=0):
        self.server=await asyncio.start_server(self.handle,host='127.0.0.1',port=port,ssl=self.context,ssl_handshake_timeout=2,limit=MAX)
        return self.server.sockets[0].getsockname()[1]
    async def stop(self):
        self.broker.revoke();self.server.close();await self.server.wait_closed()
    async def handle(self,reader,writer):
        try:
            cert=writer.get_extra_info('ssl_object').getpeercert(binary_form=True)
            if not cert or not hmac.compare_digest(hashlib.sha256(cert).digest(),self.client_sha256):raise PermissionError('wrong peer')
            req=await receive(reader)
            if type(req) is not dict:raise ValueError('invalid request')
            cap=base64.b64decode(req.get('cap',''),validate=True);device=req.get('device');op=req.get('op')
            if type(device) is not str:raise ValueError('invalid device')
            if op=='read' and set(req)=={'op','cap','device'}:method=self.broker.snapshot;args=(cap,device)
            elif op=='command' and set(req)=={'op','cap','device','field','value'}:method=self.broker.command;args=(cap,device,req['field'],req['value'])
            else:raise ValueError('unsupported operation')
            if self._semaphore.locked():raise RuntimeError('broker busy')
            async with self._semaphore:result=await asyncio.to_thread(method,*args)
            await send(writer,{'ok':True,'snapshot':result})
        except Exception:
            try:await send(writer,{'ok':False})
            except Exception:pass
        finally:
            writer.close()
            try:await writer.wait_closed()
            except Exception:pass

class TLSBridgeClient:
    def __init__(self,port,context,server_sha256,capability):
        if type(capability) is not bytes or len(capability)!=32 or context.verify_mode!=ssl.CERT_REQUIRED or not context.check_hostname or type(server_sha256) is not bytes or len(server_sha256)!=32:raise ValueError('TLS trust and scoped capability required')
        self.port=port;self.context=context;self.server_sha256=server_sha256;self._cap=base64.b64encode(capability).decode()
    async def request(self,op,device,**kwargs):
        reader,writer=await asyncio.wait_for(asyncio.open_connection('127.0.0.1',self.port,ssl=self.context,server_hostname='localhost',ssl_handshake_timeout=2,limit=MAX),3)
        try:
            cert=writer.get_extra_info('ssl_object').getpeercert(binary_form=True)
            if not cert or not hmac.compare_digest(hashlib.sha256(cert).digest(),self.server_sha256):raise PermissionError('wrong server')
            await send(writer,dict(op=op,device=device,cap=self._cap,**kwargs));obj=await receive(reader)
            if obj.get('ok') is not True or type(obj.get('snapshot')) is not dict:raise PermissionError('rejected or outcome unknown')
            return obj['snapshot']
        finally:
            writer.close()
            try:await writer.wait_closed()
            except Exception:pass
    async def snapshot(self,device):return await self.request('read',device)
    async def command(self,device,field,value):return await self.request('command',device,field=field,value=value)
