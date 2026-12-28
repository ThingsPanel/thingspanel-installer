from prepare_catalog import operator_scopes
import re
cases={
 'BROADLINK_ALLOWED_IPS':(['10.1.0.1,192.168.1.5','172.16.0.2'],['127.0.0.1','172.32.1.1','0.0.0.0','8.8.8.8','*','192.168.1.1/24']),
 'MEROSS_ALLOWED_IPS':(['192.168.5.20'],['8.8.8.8','::1','*','127.0.0.1']),
 'MQTT_SOURCE_BROKER':(['ssl://iot.example.test:8883','tcp://192.168.5.20:1883'],['http://localhost:80','tcp://user:pass@host:1883','ssl://host:8883/path','tcp://host:1883?x=1','tcp://host:1883#p']),
 'MQTT_SOURCE_ALLOWED_PREFIXES':(['living','one/two, x-y/z_1'],['living/#','living/+','/living','living/','a/b/c/d/e/f/g']),
 'MYSENSORS_ALLOWED_CHANNELS':(['living/0-254','one/two/12-0, x-y/254-254'],['living/255-1','living/01-0','living/-1-2','living/*','living/1-2/#','living/1-256'])
}
for specs in operator_scopes.values():
 for name,x in specs.items():
  valid,invalid=cases[name];assert all(re.fullmatch(x['pattern'],v) for v in valid);assert all(not re.fullmatch(x['pattern'],v) for v in invalid)
print('operator pattern test PASS: five fields,', sum(len(x[0]) for x in cases.values()), 'valid,',sum(len(x[1]) for x in cases.values()), 'invalid representative cases')
