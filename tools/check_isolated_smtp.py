"""Exercise the original SMTP adapter with a throwaway TLS receiver, internal network only."""

import ipaddress
import json
import os
import secrets
import subprocess as sp
import tempfile
from pathlib import Path

CLIENT = r"""
import json,os,socket,ssl,datetime as dt,threading,urllib.request as u,time
cert='/test/chain.pem'
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(cert,'/test/key.pem')
inbox=[]
def receive():
    sock=socket.socket()
    sock.bind(('0.0.0.0',2465))
    sock.listen()
    with ctx.wrap_socket(sock.accept()[0],server_side=True) as conn:
        f=conn.makefile('rwb',buffering=0)
        f.write(b'220 sink ESMTP\r\n')
        for line in f:
            verb=line.split()[0]
            if verb==b'EHLO':f.write(b'250-sink\r\n250 AUTH PLAIN\r\n')
            elif verb==b'AUTH':f.write(b'235 authenticated\r\n')
            elif verb in (b'MAIL',b'RCPT'):f.write(b'250 OK\r\n')
            elif verb==b'DATA':
                f.write(b'354 input\r\n')
                raw=b''
                while True:
                    data=f.readline()
                    assert data and len(raw)<65536
                    if data==b'.\r\n':break
                    raw+=data
                assert b'receiver@example.invalid' in raw
                inbox.append(1)
                f.write(b'250 accepted\r\n')
            elif verb==b'QUIT':
                f.write(b'221 bye\r\n')
                break
            else:raise RuntimeError('unexpected SMTP command')
threading.Thread(target=receive,daemon=True).start()
client=u.build_opener(u.ProxyHandler({}),u.HTTPSHandler(context=ssl.create_default_context(cafile=cert)))
def call(route,body=None):
    req=u.Request('https://adapter:5443/'+route,data=json.dumps(body).encode() if body else None,headers={'Authorization':'Bearer '+os.environ['NOTIFICATION_PLUGIN_TOKEN'],'Content-Type':'application/json'})
    return client.open(req,timeout=12)
for _ in range(540):
    try:
        with call('healthz') as r:assert r.status==200
        break
    except OSError:time.sleep(1)
else:raise RuntimeError('adapter unavailable')
body=dict(api_version='1.0',delivery_id='d-1',attempt_id='a-1',instance_id='i-1',tenant_id='t-1',config_version=1,channel='email',recipient=dict(kind='email',address='receiver@example.invalid'),content=dict(kind='text',title='isolated',text='fixture'),config=dict(host='sink',port=2465,ssl=True,from_email='sender@example.invalid',from_password='synthetic'),expires_at=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=5)).isoformat())
with call('v1/send',body) as r:
    result=json.load(r)
    print(json.dumps(dict(outcome=result.get('outcome'),messages=len(inbox),tls=True,external=0)),flush=True)
    assert result['outcome']=='accepted' and inbox==[1]
"""


def main():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from config.native.isolated import docker, images, require

    require(
        docker(
            "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
        ).startswith("unix:///")
        and not os.getenv("DOCKER_HOST"),
        "local Docker only",
    )
    index = images()
    backend = next(
        v[0] for k, v in index.items() if k.endswith("/thingspanel-go:v1.4.11")
    )
    net = "t07mail" + secrets.token_hex(8)
    env = dict(os.environ, NOTIFICATION_PLUGIN_TOKEN=secrets.token_hex(32))
    with tempfile.TemporaryDirectory(dir="/tmp") as temp:
        base = Path(temp).resolve()
        cert = base / "chain.pem"
        sp.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=sink",
                "-addext",
                "subjectAltName=DNS:sink,DNS:adapter",
                "-keyout",
                base / "key.pem",
                "-out",
                cert,
            ],
            check=True,
            stderr=sp.DEVNULL,
        )
        handles = []
        docker("network", "create", "--internal", net)
        try:
            require(
                docker("network", "inspect", net, "--format", "{{.Internal}}")
                == "true",
                "not internal",
            )

            def start(name, *args):
                cmd = [
                    "docker",
                    "create",
                    "--pull",
                    "never",
                    "--name",
                    net + "-" + name,
                    "--network",
                    net,
                    "--network-alias",
                    name,
                    "--cap-drop=ALL",
                    "--read-only",
                    "--security-opt=no-new-privileges",
                    "-v",
                    str(base) + ":/test:ro",
                    "-e",
                    "NOTIFICATION_PLUGIN_TOKEN",
                    *args,
                ]
                handles.append(
                    sp.check_output(cmd, env=env, text=True, timeout=300).strip()
                )
                sp.run(
                    ["docker", "start", handles[-1]],
                    check=True,
                    timeout=480,
                    stdout=sp.DEVNULL,
                )

            start(
                "sink", index["python:3.12-alpine"][0], "python3", "-IB", "-c", CLIENT
            )
            ip = ipaddress.IPv4Address(
                json.loads(docker("inspect", handles[0]))[0]["NetworkSettings"][
                    "Networks"
                ][net]["IPAddress"]
            )
            require(ip.is_private, "private network required")
            start(
                "adapter",
                "--entrypoint",
                "/usr/local/bin/notification-smtp",
                "-e",
                "SSL_CERT_FILE=/test/chain.pem",
                "-e",
                "NOTIFICATION_TLS_CERT=/test/chain.pem",
                "-e",
                "NOTIFICATION_TLS_KEY=/test/key.pem",
                "-e",
                "NOTIFICATION_PLUGIN_LISTEN=:5443",
                "-e",
                "NOTIFICATION_SMTP_ALLOWED_SERVERS=sink:2465",
                "-e",
                "NOTIFICATION_SMTP_ALLOWED_CIDRS=" + str(ip) + "/32",
                backend,
            )
            require(
                sp.check_output(["docker", "wait", handles[0]], timeout=300).strip()
                == b"0",
                "local acceptance failed",
            )
            print(docker("logs", handles[0]))
        finally:
            if handles:
                docker("rm", "-f", *handles)
            docker("network", "rm", net)


if __name__ == "__main__":
    main()
