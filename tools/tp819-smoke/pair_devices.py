"""Synthetic COMLI endpoint and internal-only callback on a disposable lab network."""
import json
import secrets
import socketserver
import subprocess
import threading
import time
import urllib.request
import urllib.error
from functools import reduce
from operator import xor

from lab_api import api


class FixtureServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


class Comli(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        if self.rfile.read(13) == b'\x020102401002\x03\x07':
            frame = b'0000401002\x00\x2a\x03'
            self.wfile.write(b'\x02'+frame+bytes([reduce(xor,frame)]))


def bind(tenant, pid, cfg, key):
    def post(path, data):
        return api('POST','/api/v1/'+path,tenant,data)
    plugin = api('GET','/api/v1/service/plugin/info',tenant,query={'service_identifier':pid})
    voucher = json.dumps(cfg,separators=(',',':'))
    name = 'fixture-'+pid
    access = api('POST','/api/v1/service/access',tenant,{'name':name,'service_plugin_id':plugin['id'],'voucher':voucher},
                 headers={'Idempotency-Key':'pair-access-'+pid})
    device, = api('GET','/api/v1/service/access/device/list',tenant,query={'voucher':voucher,'page':1,'page_size':10})['list']
    model = post('device/template',{'name':name,'description':'Synthetic only'})
    if not isinstance(model,dict) or not model.get('id'):
        models = api('GET','/api/v1/device/template',tenant,query={'name':name,'page':1,'page_size':10})
        model, = [x for x in models['list'] if x.get('name')==name]
    post('device/model/telemetry',{'device_template_id':model['id'],'data_identifier':key,'data_name':key,
                                  'unit':'','data_type':'Number','read_write_flag':'R','description':''})
    config = post('device_config',{'name':name,'device_type':'1','protocol_type':'MQTT',
                                   'device_conn_type':'B','device_template_id':model['id']})
    created = post('device/service/access/batch',{'service_access_id':access['id'],'device_list':[
        {'device_name':name,'device_number':device['device_number'],'device_config_id':config['id'],
         'protocol_config':device['protocol_config']}]})
    if isinstance(created,list) and len(created)==1:
        row, = created
    else:
        rows = api('GET','/api/v1/device/list',tenant,query={'name':name,'page':1,'page_size':10})
        row, = [x for x in (rows if isinstance(rows,list) else rows['list']) if x.get('name')==name]
    assert row.get('id') and row.get('name',name)==name
    print(pid,'PASS discovery, read-only field and device binding',flush=True)
    return row['id']


def callback(image, token):
    ids = subprocess.check_output(['docker','ps','-q','--filter','ancestor='+image],text=True).split()
    cid, = ids
    networks = json.loads(subprocess.check_output(['docker','inspect','-f','{{json .NetworkSettings.Networks}}',cid]))
    ip, = [v['IPAddress'] for v in networks.values() if v['IPAddress'].startswith('172.31.219.')]
    data = {'DevEUI_uplink':{'Time':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'DevEUI':'0102030405060708',
                             'FPort':2,'FCntUp':12,'payload_hex':'abcd'}}
    url = 'http://'+ip+':9002/thingpark/route-a'
    def send(body, credential):
        req = urllib.request.Request(url,body,{'Content-Type':'application/json','Authorization':'Bearer '+credential})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=10) as response:
                return response.status
        except urllib.error.HTTPError as exc:
            return exc.code
    payload = json.dumps(data).encode()
    assert send(payload,'invalid')==401
    assert send(b'not-json',token)==400
    assert send(payload,token)==204
    print('PASS isolated callback 401/400/204',flush=True)


def exercise(plugin, tenant):
    pid = plugin['id']
    token = secrets.token_hex(32)
    abb = pid=='abb-comli'
    cfg = {'source_id':'comli-line','host':'172.31.219.1','port':2000,'station':1,
           'points':[{'name':'counter','type':'UINT16','register':1}]} if abb else {
           'source_id':'route-a','webhook_id':'route-a','webhook_token':token,'device_euis':'0102030405060708'}
    key, value = ('counter',42) if abb else ('FPort',2)
    with FixtureServer(('172.31.219.1',2000),Comli) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            device = bind(tenant,pid,cfg,key)
            for i in range(24):
                time.sleep(5)
                if not abb and i in (2,8,15):
                    callback(plugin['image_id'],token)
                rows = api('GET','/api/v1/telemetry/datas/current/'+device,tenant)
                if any(r.get('device_id')==device and r.get('ts') and r.get('key')==key
                       and r.get('value')==value for r in rows or []):
                    print(pid,'PASS tenant telemetry',key,value,flush=True)
                    return
            raise TimeoutError('tenant telemetry')
        finally:
            server.shutdown()
