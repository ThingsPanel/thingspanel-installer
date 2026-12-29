"""Synthetic per-service credentials only on disposable hosted test runner."""
import hashlib,json,os,pwd,secrets,ssl,sys,time,signal
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from test_tls_ipc import certificates
from test_tp_broker import TLSFixture
from test_process_runtime import private

def provision():
    base=Path('/etc/tp-home-bridge');root=Path('/run/tp-home-bridge-ci');root.mkdir(mode=0o700);base.mkdir(mode=0o711);os.chmod(base,0o711) # explicit traverse only; global umask remains 077
    with TLSFixture() as f:
        certificates(root);b={'aid':2,'tenant':'tenant-a','device':'dev-a','name':'Lab switch','kind':'switch','writable':True};cap=secrets.token_hex(32)
        def pin(n):return hashlib.sha256(ssl.PEM_cert_to_DER_cert((root/(n+'.pem')).read_text())).hexdigest()
        def write_dir(role,items):
            d=base/role;d.mkdir(mode=0o700);account=pwd.getpwnam('tp-home-'+role)
            for name,data in items.items():
                dest=Path(private(d/name,data));os.chown(dest,account.pw_uid,account.pw_gid)
            os.chown(d,account.pw_uid,account.pw_gid)
        def tls_conf(d,n):return {k:str(d/v) for k,v in [('tls_ca','ca.pem'),('tls_cert',n+'.pem'),('tls_key',n+'.key')]}
        bd=base/'broker';vd=base/'bridge';bp={'tenant':'tenant-a','scopes':[{'binding':b,'points':[{'remote_key':'power','field':'on'}],'commands':[{'field':'on','identify':'set_power','argument':'on'}]}],'upstream_origin':f.url,'upstream_ca':str(bd/'upstream.pem'),'upstream_key_file':str(bd/'upstream.key'),'capability_file':str(bd/'cap'),'client_pin':pin('client'),'ipc_port':51876,**tls_conf(bd,'server')}
        vp={'tenant':'tenant-a','bridge_id':'lab-bridge','bindings':[b],'state_directory':'/var/lib/tp-home-bridge','state_key_file':str(vd/'master'),'capability_file':str(vd/'cap'),'server_pin':pin('server'),'ipc_port':51876,'hap_port':51877,'enrollment_file':str(vd/'permit'),'lan_ipv4':'192.168.231.1',**tls_conf(vd,'client')}
        common=lambda n:{x:(root/x).read_bytes() for x in ('ca.pem',n+'.key',n+'.pem')}
        write_dir('broker',{'config.json':json.dumps(bp),'upstream.pem':f.cert.read_bytes(),'upstream.key':f.key,'cap':cap,**common('server')})
        write_dir('bridge',{'config.json':json.dumps(vp),'master':secrets.token_hex(32),'permit':json.dumps({'nonce':secrets.token_hex(16),'expires_at':int(time.time())+180,'pin':'348-19-527'}),'cap':cap,**common('client')})
        (root/'ready').touch();
        while True:
            f.observed=time.time();(root/'posts').write_text(str(len(f.posts)));time.sleep(.08)
if __name__=='__main__':
    assert os.getuid()==0 and os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('RUNNER_OS')=='Linux'
    try:provision()
    except Exception as e:print('fixture failed '+type(e).__name__,file=sys.stderr);raise SystemExit(1)
