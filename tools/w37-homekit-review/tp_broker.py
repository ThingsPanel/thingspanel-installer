"""Operator-controlled, scoped review broker. Never place platform API key in HAP.
No listener, production deployment or account provided by this module. Only an
explicit allowlist, fixed HTTPS origin and field identities are accepted.
"""
import json, ssl, urllib.request, urllib.parse, uuid, time, threading, re, hmac
from dataclasses import dataclass
from tp_telemetry import mapped_snapshot, independent_readback
from bridge import SPECS, valid

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs): return None

class StockTransport:
    def __init__(self, origin, api_key, *, ca_file=None):
        p=urllib.parse.urlsplit(origin)
        if p.scheme!='https' or not p.hostname or p.username or p.password or p.path not in ('','/') or p.query or p.fragment or not api_key:
            raise ValueError('fixed HTTPS origin and operator key required')
        self.origin=origin.rstrip('/')
        self._key=api_key
        self._opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=ca_file)))
    def request(self, method, path, body=None, timeout=2):
        headers={'Accept':'application/json','x-api-key':self._key}
        data=None
        if body is not None:headers['Content-Type']='application/json';data=json.dumps(body,separators=(',',':')).encode()
        request=urllib.request.Request(self.origin+path,method=method,headers=headers,data=data)
        with self._opener.open(request,timeout=timeout) as response:
            raw=response.read(262145)
            if len(raw)>262144:raise ValueError('response too large')
            obj=json.loads(raw)
        if type(obj) is not dict or type(obj.get('code')) is not int or obj['code'] not in (0,200) or 'data' not in obj:
            raise ValueError('invalid API envelope')
        return obj['data']

@dataclass(frozen=True)
class Command:
    field:str
    identify:str
    argument:str

@dataclass(frozen=True)
class Scope:
    binding:object
    points:tuple
    commands:tuple=()

_ID=re.compile(r'[a-zA-Z0-9_-]{1,36}\Z')
_KEY=re.compile(r'[a-zA-Z0-9_.-]{1,128}\Z')

class ScopedBroker:
    """Only this process has the upstream admin credential. Calls need a separate
    bridge-specific capability, exact ID+field, and one in-flight op per device.
    Production token provisioning/revocation and authenticated IPC not supplied.
    """
    def __init__(self, transport, tenant, scopes, capability):
        if not tenant or not isinstance(capability,bytes) or len(capability)!=32 or not 1<=len(scopes)<=32:
            raise ValueError('explicit scope required')
        self.transport=transport;self._capability=capability;self._revoked=False
        self.scopes={};self._locks={};self._sequence={};self._guard=threading.Lock()
        for scope in scopes:
            b=scope.binding
            fields=set(SPECS[b.kind][1].values())
            if b.tenant!=tenant or not _ID.fullmatch(b.device) or b.device in self.scopes or fields!={p.field for p in scope.points} or len(fields)!=len(scope.points) or len({p.remote_key for p in scope.points})!=len(fields) or any(not _KEY.fullmatch(p.remote_key) for p in scope.points):
                raise ValueError('invalid mapping')
            cmdfields={c.field for c in scope.commands}
            if len(cmdfields)!=len(scope.commands) or (scope.commands and not b.writable) or cmdfields-fields or any(c.field not in ('on','brightness') or not _KEY.fullmatch(c.identify) or not _KEY.fullmatch(c.argument) for c in scope.commands):raise ValueError('invalid command mapping')
            self.scopes[b.device]=scope;self._locks[b.device]=threading.Lock();self._sequence[b.device]=0
    def revoke(self):
        with self._guard:self._revoked=True
    def _scope(self,cap,device):
        with self._guard:
            if self._revoked or type(cap) is not bytes or not hmac.compare_digest(cap,self._capability) or device not in self.scopes:raise PermissionError('scope denied')
            return self.scopes[device]
    def _read(self,s):
        return self.transport.request('GET','/api/v1/telemetry/datas/current/'+s.binding.device)
    def snapshot(self,cap,device):
        s=self._scope(cap,device)
        with self._locks[device]:
            self._scope(cap,device)
            data,ts=mapped_snapshot(self._read(s),binding=s.binding,points=s.points)
            self._scope(cap,device)
            return self._result(s,data,ts)
    def _result(self,s,data,ts):
        b=s.binding;self._sequence[b.device]+=1
        return {'tenant':b.tenant,'device':b.device,'seq':self._sequence[b.device], 'observed':min(ts.values()),'data':data}
    def command(self,cap,device,field,value):
        s=self._scope(cap,device)
        c=next((x for x in s.commands if x.field==field),None)
        if not c or not valid(field,value):raise PermissionError('command not allowlisted')
        # Fail fast instead of queueing stale actions. No retransmission of a
        # request with uncertain outcome. An explicit new user request is needed.
        lock=self._locks[device]
        if not lock.acquire(blocking=False):raise RuntimeError('device operation in flight')
        try:
            self._scope(cap,device)
            _,previous=mapped_snapshot(self._read(s),binding=s.binding,points=s.points)
            issued=time.time()
            body={'device_id':device,'identify':c.identify,'value':json.dumps({c.argument:value},separators=(',',':')),'idempotency_key':uuid.uuid4().hex,'expires_at':int((issued+10)*1000),'ack_timeout_seconds':5}
            self._scope(cap,device)
            result=self.transport.request('POST','/api/v1/command/datas/pub',body)
            if type(result) is not dict or result.get('status')!='accepted':raise ValueError('not accepted')
            # UUID as generated by platform. Never accept origin/path from response.
            mid=str(uuid.UUID(result['message_id']))
            if mid!=result['message_id']:raise ValueError('invalid receipt')
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                self._scope(cap,device)
                status=self.transport.request('GET','/api/v1/command/datas/status/'+mid,timeout=1)
                if type(status) is not dict or status.get('device_id')!=device or status.get('message_id')!=mid:raise PermissionError('receipt scope mismatch')
                state=status.get('status')
                if state=='device_reported_success':
                    # A real receipt and telemetry commit can arrive separately.
                    # Re-read observations within the existing deadline only;
                    # never reissue the physical write. Scope failures still stop.
                    try:
                        fields,times=independent_readback(self._read(s),binding=s.binding,points=s.points,previous_times=previous,field=field,wanted=value,issued_at=issued)
                    except ValueError:
                        time.sleep(.05);continue
                    self._scope(cap,device)
                    return self._result(s,fields,times)
                if state not in ('accepted','dispatching','broker_acknowledged'):raise RuntimeError('unconfirmed command')
                time.sleep(.05)
            raise TimeoutError('command outcome uncertain')
        finally:lock.release()
