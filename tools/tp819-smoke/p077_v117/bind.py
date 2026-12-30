#!/usr/bin/env python3
"""Create two alternate profile fixtures through real tenant discovery and bind API."""
from lab_api import *
from fixture import KINDS, voucher_for, number_for, model_fields, phase_write, remote_id

admin,tenant=init()
catalog=api('GET','/api/v1/plugin/catalog',admin)
entry=next(e for e in catalog if e['id']=='http-poll')
assert entry['installation']['state']=='enabled' and entry['installation']['health']=='ok'
plugin=api('GET','/api/v1/service/plugin/info',tenant,query={'service_identifier':'http-poll'})
assert isinstance(plugin,dict) and plugin.get('id')
plugin_id=plugin['id']
form=api('GET','/api/v1/service/access/voucher/form',tenant,query={'service_plugin_id':plugin_id})
assert 'poll_config' in json.dumps(form)
anchor=int(time.time())-60
phase_write('baseline')
state={'anchor':anchor,'profiles':{}}
for i,kind in enumerate(KINDS):
    voucher=voucher_for(kind)
    expected=number_for(kind)
    name='TP819-P077-CI-'+kind
    access=api('POST','/api/v1/service/access',tenant,{'name':name,'service_plugin_id':plugin_id,'voucher':voucher},
               headers={'Idempotency-Key':'tp819-p077-'+kind+'-access'})
    assert isinstance(access,dict) and access.get('id')
    print('PASS',kind,'access create',flush=True)
    discovered=api('GET','/api/v1/service/access/device/list',tenant,query={'voucher':voucher,'page':1,'page_size':10})
    rows=discovered.get('list',[])
    assert len(rows)==1 and rows[0]['device_number']==expected and rows[0].get('is_bind',False) is False
    protocol_raw=rows[0]['protocol_config']
    protocol=json.loads(protocol_raw)
    # Assert producer supplies the identifier, NOT a harness workaround.
    assert protocol=={'remote_id':remote_id(kind),'device_number':expected}
    print('PASS',kind,'external identity discovery',flush=True)
    template=api('POST','/api/v1/device/template',tenant,{'name':name,'description':'Synthetic P077 read-only lab fixture'})
    if isinstance(template,dict) and template.get('id'):
        template_id=template['id']
    else:
        hits=[r for r in api('GET','/api/v1/device/template',tenant,query={'name':name,'page':1,'page_size':10})['list'] if r['name']==name]
        assert len(hits)==1
        template_id=hits[0]['id']
    for field in model_fields(kind):
        api('POST','/api/v1/device/model/telemetry',tenant,{**field,'device_template_id':template_id})
    cfg=api('POST','/api/v1/device_config',tenant,{'name':name+'-config','device_type':'1','protocol_type':'MQTT','device_conn_type':'B','device_template_id':template_id})
    assert isinstance(cfg,dict) and cfg.get('id')
    print('PASS',kind,'native model config create',flush=True)
    result=api('POST','/api/v1/device/service/access/batch',tenant,{'service_access_id':access['id'],'device_list':[{'device_name':name,'device_number':expected,'device_config_id':cfg['id'],'protocol_config':protocol_raw}]})
    if isinstance(result,list) and len(result)==1:
        d=result[0]
    else:
        hits=[r for r in api('GET','/api/v1/device/list',tenant,query={'name':name,'page':1,'page_size':10})['list'] if r['name']==name]
        assert len(hits)==1
        d=hits[0]
    assert d.get('id') and d['device_number']!=expected and d['device_number'].startswith('svc-')
    state['profiles'][kind]={'voucher':voucher,'device_number':expected,'device_id':d['id'],'access_id':access['id']}
    save_private('p077-bound.json',state)
    print('PASS',kind,'real discovery and bind API',flush=True)
assert len({p['device_id'] for p in state['profiles'].values()})==len(KINDS)
