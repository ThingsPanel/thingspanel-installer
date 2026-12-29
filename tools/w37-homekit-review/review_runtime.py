"""Isolated review runner. Explicit operator config, one tenant, localhost only.
Broker and bridge are separate OS processes with different secret inputs.
Not published, not a supported Agent install or production credential store.
"""
import argparse,asyncio,base64,json,logging,os,signal,ssl,stat,sys,secrets,re
from pathlib import Path
from bridge import Binding,build
from secure_state import ScopedEncoder,state_path
from tp_telemetry import Point
from tp_broker import Scope,Command,StockTransport,ScopedBroker
from tls_ipc import TLSBroker,TLSBridgeClient
from async_bridge import DeferredDriver,CachedSource

# Disable all third-party logging in review runtime (HAP protocol debug may
# print paired content, and upstream transport errors can include secrets).
logging.disable(logging.CRITICAL)

def private_file(path,max_size=262144):
    p=Path(path);fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:raise PermissionError('private file required')
        data=f.read(max_size+1)
        if len(data)>max_size:raise ValueError('private file too large')
        return data

def secret(path):return private_file(path,max_size=4096).strip()
def raw32(path):
    raw=secret(path)
    if not re.fullmatch(b'[a-fA-F0-9]{64}',raw):raise ValueError('32-byte secret required')
    data=bytes.fromhex(raw.decode())
    if data==bytes(32):raise ValueError('zero secret forbidden')
    return data

def config(path,keys):
    conf=json.loads(private_file(path))
    if type(conf) is not dict or set(conf)!=set(keys):raise ValueError('unexpected config fields')
    return conf

def ssl_context(conf,server=False):
    # Validate private TLS key before OpenSSL reopens it. Operator-only file
    # directory is required in real deployment; no mutable shared secrets mount.
    private_file(conf['tls_key']);ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER) if server else ssl.create_default_context(cafile=conf['tls_ca'])
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    if server:ctx.verify_mode=ssl.CERT_REQUIRED;ctx.load_verify_locations(conf['tls_ca'])
    ctx.load_cert_chain(conf['tls_cert'],conf['tls_key']);return ctx

def signals():
    stop=asyncio.Event();loop=asyncio.get_running_loop()
    for s in (signal.SIGTERM,signal.SIGINT):loop.add_signal_handler(s,stop.set)
    return stop

def scoped_port(port):
    if type(port) is not int or not 1024<=port<=65535:raise ValueError('explicit local port required')
    return port

async def broker(path):
    conf=config(path,['tenant','scopes','upstream_origin','upstream_ca','upstream_key_file','capability_file','client_pin','tls_ca','tls_cert','tls_key','ipc_port'])
    scopes=[]
    for item in conf['scopes']:
        if set(item)!= {'binding','points','commands'}:raise ValueError('invalid scope')
        scopes.append(Scope(Binding(**item['binding']),tuple(Point(**p) for p in item['points']),tuple(Command(**c) for c in item['commands'])))
    backend=StockTransport(conf['upstream_origin'],secret(conf['upstream_key_file']).decode(),ca_file=conf['upstream_ca'])
    instance=ScopedBroker(backend,conf['tenant'],scopes,raw32(conf['capability_file']))
    server=TLSBroker(instance,ssl_context(conf,server=True),bytes.fromhex(conf['client_pin']));stop=signals()
    await server.start(scoped_port(conf['ipc_port']));print('broker ready',flush=True)
    try:await stop.wait()
    finally:await server.stop()

async def bridge(path):
    conf=config(path,['tenant','bridge_id','bindings','state_directory','state_key_file','capability_file','server_pin','tls_ca','tls_cert','tls_key','ipc_port','hap_port','enrollment_code_file'])
    bindings=[Binding(**b) for b in conf['bindings']]
    c=TLSBridgeClient(scoped_port(conf['ipc_port']),ssl_context(conf),bytes.fromhex(conf['server_pin']),raw32(conf['capability_file']));source=CachedSource(c,bindings)
    for b in bindings:await source.refresh(b)
    encoder=ScopedEncoder(raw32(conf['state_key_file']),conf['tenant'],conf['bridge_id'],bindings)
    d=DeferredDriver(address='127.0.0.1',listen_address='127.0.0.1',port=scoped_port(conf['hap_port']),persist_file=state_path(conf['state_directory']),encoder=encoder,loop=asyncio.get_running_loop())
    # Only isolated review: never print HAP setup secret. Explicit synthetic
    # operator enrollment code read from private file; otherwise never opens.
    code=conf['enrollment_code_file']
    if code is not None:
        raw=secret(code)
        if not re.fullmatch(b'[0-9]{3}-[0-9]{2}-[0-9]{3}',raw):raise ValueError('invalid explicit setup code')
        d.state.pincode=raw
    d.safe_mode=True;view=build(d,conf['tenant'],bindings,source);stop=signals();d.aio_stop_event=asyncio.Event()
    if code is not None and not d.state.paired:d.open_fixture_enrollment(60)
    await d.http_server.async_start(d.loop)
    # No mDNS advertisement in this separate-process localhost review mode.
    print('bridge ready '+d.state.mac,flush=True)
    poll=asyncio.create_task(source.poll(list(view.accessories.values())))
    try:await stop.wait()
    finally:
        source.invalidate();poll.cancel()
        try:await poll
        except asyncio.CancelledError:pass
        d.aio_stop_event.set();d.http_server.async_stop()
        if d.http_server.server:await d.http_server.server.wait_closed()

def main():
    p=argparse.ArgumentParser();p.add_argument('role',choices=('broker','bridge'));p.add_argument('config');args=p.parse_args()
    try:asyncio.run((broker if args.role=='broker' else bridge)(args.config))
    except Exception:
        print('review runtime refused or stopped',file=sys.stderr);raise SystemExit(1)
if __name__=='__main__':main()
