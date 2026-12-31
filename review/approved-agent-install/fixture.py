import sys,socket,struct,json
from http.server import HTTPServer,BaseHTTPRequestHandler
kind,phase=sys.argv[1:3]
def seen():
    print('SYNTHETIC_DEVICE_REQUEST',flush=True)
def serve_tcp():
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        s.bind(('0.0.0.0',55443));s.listen()
        while True:
            c,_=s.accept()
            with c:
                line=c.makefile('rb').readline(16384);seen()
                req=json.loads(line)
                assert req=={'id':1,'method':'get_prop','params':['power','bright','ct','rgb','name']}
                r={'id':1,'result':['off','50','3000','0','Lamp']} if phase=='valid' else {'id':2,'result':['on','90','3000','0','Lamp']}
                c.sendall((json.dumps(r)+'\r\n').encode())
def serve_udp():
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        s.bind(('0.0.0.0',56700))
        while True:
            b,addr=s.recvfrom(4096);seen()
            assert len(b)==36 and struct.unpack_from('<H',b,32)[0]==101
            r=bytearray(88);r[:36]=b
            struct.pack_into('<H',r,0,88);struct.pack_into('<H',r,32,107)
            struct.pack_into('<HHHH',r,36,0,0,65535,3000);struct.pack_into('<H',r,46,0)
            if phase!='valid':r[23]=(r[23]+1)%256
            s.sendto(r,addr)
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        seen()
        if phase!='valid':
            b=b'ret=KO,pow=0'
        elif self.path=='/aircon/get_control_info': b=b'ret=OK,pow=0,mode=3,stemp=24.5'
        elif self.path=='/aircon/get_sensor_info': b=b'ret=OK,htemp=23.0,otemp=--,hhum=0'
        else: raise RuntimeError('unexpected route')
        self.send_response(200);self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
if kind=='yeelight':serve_tcp()
elif kind=='lifx-local':serve_udp()
else:HTTPServer(('0.0.0.0',80),H).serve_forever()
