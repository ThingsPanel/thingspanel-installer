"""W37 review fixture: independent HAP server, explicit tenant/device allowlist.
Only laboratory backend contract; no production ThingsPanel API registration.
"""
from dataclasses import dataclass
import time
import copy
import os
import tempfile
from pyhap.accessory import Accessory, Bridge
from pyhap.accessory_driver import AccessoryDriver
from pyhap.const import HAP_SERVER_STATUS as Status

@dataclass(frozen=True)
class Binding:
    aid: int
    tenant: str
    device: str
    name: str
    kind: str
    writable: bool = False

SPECS = {
    'switch': ('Switch', {'On': 'on'}),
    'light': ('Lightbulb', {'On': 'on', 'Brightness': 'brightness'}),
    'temperature': ('TemperatureSensor', {'CurrentTemperature': 'temperature'}),
    'humidity': ('HumiditySensor', {'CurrentRelativeHumidity': 'humidity'}),
}

def valid(field, value):
    if field=='on': return type(value) is bool
    if field=='brightness': return type(value) is int and 0<=value<=100
    if field=='temperature': return type(value) in (float,int) and -100<=value<=100
    if field=='humidity': return type(value) in (float,int) and 0<=value<=100
    return False

class MappedAccessory(Accessory):
    def __init__(self,driver,binding,source):
        super().__init__(driver,binding.name,aid=binding.aid)
        self.binding=binding
        self.source=source
        self.snapshot={}
        self.seq=-1
        self.observed=0
        self.online=False
        service,fields=SPECS[binding.kind]
        self.service=self.add_preload_service(service,chars=['Brightness'] if binding.kind=='light' else None)
        self.fields={}
        for name,field in fields.items():
            char=self.service.get_characteristic(name);self.fields[field]=char
            # Explicitly eliminate writable metadata for read-only mappings. Driver
            # guards all incoming mutating values even when a malicious client disregards metadata.
            if not binding.writable:
                char._properties['Permissions']=[p for p in char._properties['Permissions'] if p!='pw']
                char._clear_cache()
            char.getter_callback=lambda f=field:self.read(f)
        self.set_info_service(manufacturer='ThingsPanel',model=binding.kind,serial_number=f'review-{binding.aid}')
    @property
    def available(self):
        return self.online and 0<=time.time()-self.observed<=30 and self.source.authorized(self.binding)
    def read(self,field):
        # Accessory discovery enumerates even unavailable things. Defaults are not
        # valid readings: explicit unavailable getter is refused by the driver.
        if not self.available or field not in self.snapshot:
            raise RuntimeError('device unavailable')
        return self.snapshot[field]
    def apply(self,snapshot, *, notify=True):
        if not self.source.authorized(self.binding):
            self.online=False;return False
        if snapshot.get('tenant')!=self.binding.tenant or snapshot.get('device')!=self.binding.device:
            return False
        seq=snapshot.get('seq');observed=snapshot.get('observed')
        data=snapshot.get('data')
        if type(seq) is not int or seq<=self.seq or type(observed) not in (int,float) or not 0<=time.time()-observed<=30 or observed<self.observed:
            return False
        if type(data) is not dict or set(data)!=set(self.fields) or not all(valid(k,v) for k,v in data.items()):
            return False
        self.snapshot=dict(data);self.seq=seq;self.observed=observed;self.online=True
        for k,v in data.items():self.fields[k].set_value(v,should_notify=notify)
        return True
    def pull(self):
        try:
            return self.apply(self.source.read(self.binding))
        except Exception:
            self.online=False;return False
    def write(self,field,value):
        if not self.binding.writable or not self.available or field not in ('on','brightness') or field not in self.fields or not valid(field,value):
            return False
        # Absolute set only; no retry. Backend must return a durable receipt and
        # provide an independent, newer observed snapshot, never echo a requested value.
        before=self.seq
        try:
            accepted=self.source.command(self.binding,field,value)
            if accepted is not True:return False
            current=self.source.read(self.binding)
            if not self.apply(current) or self.seq<=before or self.snapshot.get(field)!=value:return False
            return True
        except Exception:
            self.online=False;return False

class GuardedDriver(AccessoryDriver):
    """Reject foreign/unmapped/read-only/invalid HAP writes before upstream mutation.
    Permit one explicit normal write only (no timed-write/multi-write guessing).
    """
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        from async_pair_server import PairServer
        self.http_server=PairServer(self.http_server._addr_port,self)
        self.pair_session=None
        self.enrollment_deadline=0
        self.enrollment_consumed=False
    def setup_srp_verifier(self):
        from srp_compat import verifier
        self.srp_verifier=verifier(self.state.pincode)
    def persist(self):
        # Strict owner-only destination, atomic rename, both file and parent
        # fsync before reporting success. Stat checks assume private directory
        # inaccessible to untrusted local actors, not a shared writable folder.
        from secure_state import state_path
        from pathlib import Path
        dest=Path(self.persist_file)
        state_path(dest.parent,dest.name)
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(mode="w", dir=dest.parent, delete=False) as f:
                tmp=f.name
                self.encoder.persist(f,self.state)
                f.flush();os.fsync(f.fileno())
            os.replace(tmp,dest);tmp=None
            fd=os.open(dest.parent,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
        finally:
            if tmp is not None:os.unlink(tmp)
    def open_fixture_enrollment(self,seconds=30):
        if self.state.paired or self.enrollment_consumed or not 0<seconds<=60:
            raise PermissionError("enrollment denied")
        self.enrollment_deadline=time.monotonic()+seconds
    def pair(self,username,public,permissions):
        # A separate owner-issued short pairing window; no unattended enrollment
        # or HAP add-pairing in this candidate. Persist synchronously before M6.
        if self.state.paired or self.enrollment_consumed or time.monotonic()>=self.enrollment_deadline:
            return False
        self.enrollment_consumed=True
        previous=copy.deepcopy((self.state.paired_clients,self.state.client_properties,self.state.uuid_to_bytes))
        try:
            self.state.add_paired_client(username,public,permissions)
            self.persist()
            if os.stat(self.persist_file).st_mode&0o077:raise PermissionError("state permissions")
            return True
        except Exception:
            self.state.paired_clients,self.state.client_properties,self.state.uuid_to_bytes=previous
            # A crash/ambiguous disk outcome is not safe to resume; production
            # adapter must quarantine state. This lab rejects and closes server.
            if self.http_server.server is not None:self.http_server.async_stop()
            return False
    def unpair(self,client_uuid):
        # Local explicit removal closes ALL sessions, including the last-admin
        # cascade. Never serve stale encrypted connections or event subscriptions.
        self.state.remove_paired_client(client_uuid)
        try:
            self.persist()
        except Exception:
            # Persist failure quarantines the running server; deployment must
            # not restart from previous state until revocation is reconciled.
            if self.http_server.server is not None:self.http_server.async_stop()
            raise
        finally:
            for proto in list(self.http_server.connections.values()):
                proto.close()
    def _paired_session(self,client_addr):
        proto=self.http_server.connections.get(client_addr)
        handler=getattr(proto,"handler",None)
        return bool(handler and handler.is_encrypted and handler.client_uuid in self.state.paired_clients)
    def _failure(self,queries,status=Status.SERVICE_COMMUNICATION_FAILURE):
        return {'characteristics':[{'aid':q.get('aid',0),'iid':q.get('iid',0),'status':status} for q in queries if isinstance(q,dict)]}
    def _validate_characteristics(self,chars_query,client_addr):
        queries=chars_query.get('characteristics',[])
        if not isinstance(queries,list) or not all(type(q) is dict for q in queries):
            return self._failure([])
        if not self._paired_session(client_addr):
            return self._failure(queries,Status.INSUFFICIENT_PRIVILEGES)
        writes=[q for q in queries if 'value' in q]
        # Fail closed also for subscription to non-allowlisted/invalid characteristics.
        for q in queries:
            aid,iid=q.get('aid'),q.get('iid')
            if type(aid) is not int or type(iid) is not int:
                return self._failure(queries,Status.INVALID_VALUE_IN_REQUEST)
            acc=self.accessory.accessories.get(aid)
            if not isinstance(acc,MappedAccessory) or not acc.source.authorized(acc.binding) or iid not in {acc.iid_manager.get_iid(c) for c in acc.fields.values()}:
                return self._failure(queries)
            if set(q)-{'aid','iid','ev','value','r'} or ('ev' in q and type(q['ev']) is not bool):
                return self._failure(queries,Status.INVALID_VALUE_IN_REQUEST)
        if not writes:
            return (None,None,None)
        if len(queries)!=1 or len(writes)!=1 or 'pid' in chars_query or set(queries[0])-{'aid','iid','value'}:
            return self._failure(queries,Status.INVALID_VALUE_IN_REQUEST)
        q=writes[0];acc=self.accessory.accessories[q['aid']]
        field=next(k for k,c in acc.fields.items() if acc.iid_manager.get_iid(c)==q['iid'])
        return (acc,field,q['value'])
    def set_characteristics(self,chars_query,client_addr):
        result=self._validate_characteristics(chars_query,client_addr)
        if isinstance(result,dict):return result
        acc,field,value=result
        if acc is None:return super().set_characteristics(chars_query,client_addr)
        if self._async_only(acc):return self._failure(chars_query['characteristics'])
        if not acc.write(field,value):
            return self._failure(chars_query['characteristics'])
        # Never let upstream client_update_value optimistically overwrite state.
        # Verified readback already updated characteristic and emitted events.
        return None
    @staticmethod
    def _async_only(acc):return getattr(acc.source,"async_only",False)
    def get_characteristics(self, char_ids):
        # Upstream drops unknown AID instead of returning a failure; ensure explicit denial.
        result=super().get_characteristics(char_ids)
        seen={(c['aid'],c['iid']) for c in result['characteristics']}
        for a_i in char_ids:
            a,i=map(int,a_i.split('.'))
            if (a,i) not in seen:result['characteristics'].append({'aid':a,'iid':i,'status':Status.SERVICE_COMMUNICATION_FAILURE})
        return result

def build(driver,tenant,bindings,source):
    if not tenant or not 1<=len(bindings)<=32 or len({x.aid for x in bindings})!=len(bindings) or len({x.device for x in bindings})!=len(bindings):
        raise ValueError('invalid explicit bridge scope')
    bridge=Bridge(driver,'ThingsPanel review bridge')
    for b in sorted(bindings,key=lambda x:x.aid):
        if b.tenant!=tenant or not b.device or not b.name or type(b.aid) is not int or not 2<=b.aid<=65535 or b.aid==7 or b.kind not in SPECS or type(b.writable) is not bool or (b.writable and b.kind not in ('light','switch')) or not source.authorized(b):
            raise ValueError('binding not authorized')
        acc=MappedAccessory(driver,b,source)
        if not acc.pull():
            raise ValueError('initial verified state required')
        bridge.add_accessory(acc)
    driver.add_accessory(bridge)
    return bridge
