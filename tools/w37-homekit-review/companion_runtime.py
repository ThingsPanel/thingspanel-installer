"""Experimental separate Linux host-service runtime (not stock Agent plugin).
Run only as the provisioned distinct OS service accounts, never root or same UID.
"""
import argparse,asyncio,hashlib,hmac,json,logging,os,pwd,re,stat,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from review_runtime import private_file,secret,raw32,config,ssl_context,signals,scoped_port,broker
from bridge import Binding,build
from secure_state import ScopedEncoder,state_path
from tls_ipc import TLSBridgeClient
from async_bridge import DeferredDriver,CachedSource
from lan_discovery import LocalAdvertisement,lan_address,update_configuration

ROLES={'broker':'tp-home-broker','bridge':'tp-home-bridge'}
BRIDGE_FIELDS={'tenant','bridge_id','bindings','state_directory','state_key_file','capability_file','server_pin','tls_ca','tls_cert','tls_key','ipc_port','hap_port','enrollment_file','lan_ipv4'}

def role_check(role):
    me=pwd.getpwnam(ROLES[role]);other=pwd.getpwnam(ROLES['bridge' if role=='broker' else 'broker'])
    if os.getuid()!=me.pw_uid or os.geteuid()!=me.pw_uid or os.getgid()!=me.pw_gid or me.pw_uid in (0,other.pw_uid) or other.pw_gid in os.getgroups():raise PermissionError('separate dedicated host service identity required')
    status=dict(x.split(':',1) for x in Path('/proc/self/status').read_text().splitlines() if ':' in x)
    if any(int(status[k].strip(),16)!=0 for k in ('CapEff','CapPrm','CapAmb')) or status['NoNewPrivs'].strip()!='1':raise PermissionError('nonprivileged hardened service required')

def arm(directory,permit,driver):
    if permit is None or driver.state.paired:return
    # Explicit owner-issued, expiring setup permit; fresh nonce consumed before
    # accepting any network pairing. Same file cannot re-arm on process restart.
    obj=json.loads(private_file(permit,4096));now=time.time()
    if type(obj) is not dict or set(obj)!={'nonce','expires_at','pin'} or not isinstance(obj['nonce'],str) or not re.fullmatch('[a-f0-9]{32}',obj['nonce']) or type(obj['expires_at']) is not int or not now<obj['expires_at']<=now+300 or not isinstance(obj['pin'],str) or not re.fullmatch('[0-9]{3}-[0-9]{2}-[0-9]{3}',obj['pin']):raise ValueError('fresh setup permit required')
    marker=Path(directory)/('enrollment-'+obj['nonce'])
    try:fd=os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    except FileExistsError:return
    with os.fdopen(fd,'wb') as f:f.flush();os.fsync(f.fileno())
    parent=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(parent)
    finally:os.close(parent)
    driver.state.pincode=obj['pin'].encode();driver.open_fixture_enrollment(min(60,obj['expires_at']-now))

async def bridge(path):
    conf=config(path,BRIDGE_FIELDS);addr=lan_address(conf['lan_ipv4']);bindings=[Binding(**b) for b in conf['bindings']]
    c=TLSBridgeClient(scoped_port(conf['ipc_port']),ssl_context(conf),bytes.fromhex(conf['server_pin']),raw32(conf['capability_file']));source=CachedSource(c,bindings)
    for b in bindings:await source.refresh(b)
    state_key=raw32(conf['state_key_file']);encoder=ScopedEncoder(state_key,conf['tenant'],conf['bridge_id'],bindings)
    state=Path(conf['state_directory'])
    if state!=Path('/var/lib/tp-home-bridge') or state.resolve()!=state:raise ValueError('persistent state required')
    d=DeferredDriver(address=addr,listen_address=addr,advertised_address=addr,port=scoped_port(conf['hap_port']),persist_file=state_path(state),encoder=encoder,loop=asyncio.get_running_loop())
    d.safe_mode=True;view=build(d,conf['tenant'],bindings,source)
    # Stable setup hash after restart; no setup PIN is stored in state.
    d.state.setup_id=hmac.new(state_key,('hap-setup:'+conf['bridge_id']+':'+d.state.mac).encode(),hashlib.sha256).hexdigest()[:4].upper()
    update_configuration(d,bindings);arm(state,conf['enrollment_file'],d)
    stop=signals();d.aio_stop_event=asyncio.Event();ad=LocalAdvertisement(d,addr);tasks=[]
    try:
        # Binding must exist locally; no wildcard or bind fallback.
        await d.http_server.async_start(d.loop);await ad.start()
        tasks=[asyncio.create_task(ad.run()),asyncio.create_task(source.poll(list(view.accessories.values()))),asyncio.create_task(stop.wait())]
        print('bridge ready',flush=True)
        done,_=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
        if not stop.is_set():raise RuntimeError('bridge worker stopped')
    finally:
        source.invalidate()
        for t in tasks:t.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        await ad.stop();d.aio_stop_event.set()
        if d.http_server.server:
            d.http_server.async_stop();await d.http_server.server.wait_closed()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('role',choices=ROLES);p.add_argument('config');a=p.parse_args()
    stage='role'
    try:
        role_check(a.role);stage='runtime';asyncio.run((broker if a.role=='broker' else bridge)(a.config))
    except Exception as exc:
        import traceback
        frames=[f for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).name in ('companion_runtime.py','review_runtime.py','tp_broker.py','tp_telemetry.py','tls_ipc.py','lan_discovery.py')]
        print('companion refused '+stage+' '+type(exc).__name__+' '+','.join(Path(f.filename).name+':'+str(f.lineno) for f in frames),file=sys.stderr);raise SystemExit(1)
