"""Review-only private Unix socket boundary for a single bridge capability.
Upstream TLS API credentials remain in broker process, never sent via IPC.
Operators own private directory and authorize one bridge per broker. This is
not an installed platform endpoint or production credential enrollment.
"""
import asyncio,json,os,stat,socket,struct,base64
from pathlib import Path

MAX=16384
async def receive(reader):
    raw=await asyncio.wait_for(reader.readline(),7)
    if not raw or len(raw)>MAX or not raw.endswith(b'\n'):raise ValueError('invalid request')
    return json.loads(raw)
async def send(writer,obj):
    data=json.dumps(obj,separators=(',',':'),allow_nan=False).encode()+b'\n'
    if len(data)>MAX:raise ValueError('IPC response too large')
    writer.write(data);await asyncio.wait_for(writer.drain(),1)

class ReviewIPCServer:
    def __init__(self,broker,path,peer_uid):
        self.broker=broker;self.path=Path(path);self.peer_uid=peer_uid;self._semaphore=asyncio.Semaphore(8)
    async def start(self):
        st=self.path.parent.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or self.path.exists() or self.path.is_symlink():raise PermissionError('operator private socket directory required')
        # No other UID can connect until explicitly configured under a separate
        # operator-owned group/directory. This review fixture is same UID only.
        self.server=await asyncio.start_unix_server(self.handle,path=self.path,limit=MAX)
        os.chmod(self.path,0o600)
    async def stop(self):
        self.broker.revoke();self.server.close();await self.server.wait_closed();self.path.unlink(missing_ok=True)
    async def handle(self,reader,writer):
        try:
            sock=writer.get_extra_info('socket');_,uid,_=struct.unpack('3i',sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize('3i')))
            if uid!=self.peer_uid:raise PermissionError('peer denied')
            req=await receive(reader)
            if type(req) is not dict:raise ValueError('bad request')
            cap=base64.b64decode(req.get('cap',''),validate=True)
            device=req.get('device');op=req.get('op')
            if type(device) is not str:raise ValueError('bad device')
            if op=='read' and set(req)=={'op','cap','device'}:method=self.broker.snapshot;args=(cap,device)
            elif op=='command' and set(req)=={'op','cap','device','field','value'}:method=self.broker.command;args=(cap,device,req['field'],req['value'])
            else:raise ValueError('unsupported operation')
            # Bound concurrency, do not wait to enqueue commands. Network I/O
            # resides outside event loop, result contains only scoped snapshot.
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

class ReviewIPCClient:
    def __init__(self,path,capability):
        if type(capability) is not bytes or len(capability)!=32:raise ValueError('bridge capability required')
        self.path=path;self._capability=base64.b64encode(capability).decode()
    async def request(self,op,device,**kwargs):
        reader,writer=await asyncio.wait_for(asyncio.open_unix_connection(self.path,limit=MAX),1)
        try:
            await send(writer,dict(op=op,device=device,cap=self._capability,**kwargs))
            obj=await receive(reader)
            if obj.get('ok') is not True or type(obj.get('snapshot')) is not dict:raise PermissionError('broker rejected or outcome unknown')
            return obj['snapshot']
        finally:writer.close();await writer.wait_closed()
    async def snapshot(self,device):return await self.request('read',device)
    async def command(self,device,field,value):return await self.request('command',device,field=field,value=value)
