import json,sys,time,pathlib
from urllib.request import urlopen
from urllib.parse import urlencode
kind,phase=sys.argv[1:3]
for i in range(60):
    try:
        with urlopen('http://'+kind+':9001/health',timeout=2) as r:
            if json.load(r)['serviceIdentifier']==kind:break
    except OSError:time.sleep(.5)
else:raise RuntimeError('connector not ready')
ip='172.31.224.11' if phase=='denied' else '172.31.224.10'
if kind=='yeelight':v={'base_url':'yeelight://'+ip}
elif kind=='lifx-local':v={'host':ip,'serial':'d073d5001234'}
else:v={'base_url':'http://'+ip,'unit_id':'synthetic-hvac'}
q=urlencode({'voucher':json.dumps(v),'page':1,'page_size':10})
with urlopen('http://'+kind+':9001/api/v1/plugin/device/list?'+q,timeout=25) as r:obj=json.load(r)
if phase in ('denied','malformed'):
    assert obj.get('code')!=200
    print('PASS',kind,phase,'rejected');sys.exit(0)
assert obj.get('code')==200,obj.get('code')
d=obj['data'];assert d['total']==1 and len(d['list'])==1,d
item=d['list'][0];pc=json.loads(item['protocol_config'])
preview=json.loads(item['additional_info'])
if kind=='yeelight':
    assert preview['on'] is False and preview['brightness_pct']==50 and preview['rgb']==0,preview
elif kind=='lifx-local':
    x=preview['value'];assert x['power_pct']==0 and x['brightness_pct']==100 and x['kelvin']==3000,x
else:
    x=preview['value'];assert x['power_on'] is False and x['target_temperature_c']==24.5 and x['indoor_temperature_c']==23 and x['indoor_humidity_pct']==0 and 'outdoor_temperature_c' not in x,x
p=pathlib.Path('/lab/identity.json'); identity=pc['device_number']
if phase=='valid':p.write_text(json.dumps(identity))
else:assert json.loads(p.read_text())==identity
print('PASS',kind,phase,'correct fields, zero/false, stable identity')
