"""Single integrated stock CE/systemd/veth test, disposable CI only.
Native MQTT device emulator; no real devices/credentials or public service.
"""
import json,os,pwd,secrets,ssl,sys,time,hashlib,threading
from pathlib import Path
BASE=Path(__file__).resolve().parent.parent
sys.path[:0]=[str(BASE),str(BASE/'stock-ci')]
from stock_smoke import prepare,DeviceFixture,LoopbackStockTLS
from lab_api import api
from test_tls_ipc import certificates
from test_process_runtime import private

def provision():
    tenant,tid,device,num,user,pw,keyid,key=prepare()
    fixture=DeviceFixture(num,user,pw);fixture.open()
    try:
        for i in range(90):
            if i%10==0:fixture.report()
            rows=api('GET','/api/v1/telemetry/datas/current/'+device,tenant)
            if any(r.get('key')=='power' and r.get('value') is False and r.get('tenant_id')==tid and r.get('device_id')==device for r in rows):break
            time.sleep(.3)
        else:raise RuntimeError('native current telemetry not ready')
        base=Path('/etc/tp-home-bridge');root=Path('/run/tp-home-bridge-ci');root.mkdir(mode=0o700);base.mkdir(mode=0o711);os.chmod(base,0o711)
        certificates(root);b={'aid':2,'tenant':tid,'device':device,'name':'Lab switch','kind':'switch','writable':True};cap=secrets.token_hex(32)
        def pin(n):return hashlib.sha256(ssl.PEM_cert_to_DER_cert((root/(n+'.pem')).read_text())).hexdigest()
        def write_dir(role,items):
            d=base/role;d.mkdir(mode=0o700);account=pwd.getpwnam('tp-home-'+role)
            for name,data in items.items():
                dest=Path(private(d/name,data));os.chown(dest,account.pw_uid,account.pw_gid)
            os.chown(d,account.pw_uid,account.pw_gid)
        def tls_conf(d,n):return {k:str(d/v) for k,v in [('tls_ca','ca.pem'),('tls_cert',n+'.pem'),('tls_key',n+'.key')]}
        with LoopbackStockTLS(root,device) as https:
            bd=base/'broker';vd=base/'bridge';bp={'tenant':tid,'scopes':[{'binding':b,'points':[{'remote_key':'power','field':'on'}],'commands':[{'field':'on','identify':'set_power','argument':'on'}]}],'upstream_origin':https.address,'upstream_ca':str(bd/'upstream.pem'),'upstream_key_file':str(bd/'upstream.key'),'capability_file':str(bd/'cap'),'client_pin':pin('client'),'ipc_port':51876,**tls_conf(bd,'server')}
            vp={'tenant':tid,'bridge_id':'stock-lab','bindings':[b],'state_directory':'/var/lib/tp-home-bridge','state_key_file':str(vd/'master'),'capability_file':str(vd/'cap'),'server_pin':pin('server'),'ipc_port':51876,'hap_port':51877,'enrollment_file':str(vd/'permit'),'lan_ipv4':'192.168.231.1',**tls_conf(vd,'client')}
            common=lambda n:{x:(root/x).read_bytes() for x in ('ca.pem',n+'.key',n+'.pem')}
            write_dir('broker',{'config.json':json.dumps(bp),'upstream.pem':(root/'ca.pem').read_bytes(),'upstream.key':key,'cap':cap,**common('server')})
            write_dir('bridge',{'config.json':json.dumps(vp),'master':secrets.token_hex(32),'permit':json.dumps({'nonce':secrets.token_hex(16),'expires_at':int(time.time())+180,'pin':'348-19-527'}),'cap':cap,**common('client')})
            (root/'ready').touch();last=0;revoked=False
            while True:
                if fixture.failed.is_set():raise RuntimeError('native MQTT command failed')
                if (root/'revoke').exists() and not revoked:
                    api('PUT','/api/v1/open/keys',tenant,{'id':keyid,'status':0});revoked=True;(root/'revoked').touch()
                if time.monotonic()-last>1.5:fixture.report();last=time.monotonic()
                (root/'posts').write_text(str(fixture.count));time.sleep(.08)
    finally:fixture.close()
if __name__=='__main__':
    assert os.getuid()==0 and os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('RUNNER_OS')=='Linux'
    try:provision()
    except Exception as exc:
        import traceback
        frames=[f for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).name in ('stock_fixture.py','stock_smoke.py','lab_api.py')]
        print('DIAG '+type(exc).__name__+' '+','.join(Path(f.filename).name+':'+str(f.lineno) for f in frames),flush=True);raise SystemExit(1)
