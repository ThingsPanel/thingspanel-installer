"""Two separate synthetic Lektrico metering cases; not a resource template."""
import os,json,hashlib
from pathlib import Path
from datetime import datetime
KINDS=('1P7K','3P22K')
PORT={'1P7K':18081,'3P22K':18082}
FIELDS=[
    {'key':'power','path':'/instant_power','unit':'W','required':True},
    {'key':'session_energy','path':'/session_energy','unit':'Wh','required':True},
    {'key':'charge_time','path':'/charging_time','unit':'s','required':True},
    {'key':'state','path':'/charger_state','required':True},
    {'key':'temperature','path':'/temperature','required':True},
]
EXPECTED={
 '1P7K':{'baseline':{'power':3600,'session_energy':1200.5,'charge_time':600,'state':'C','temperature':31.7},
         'recovery':{'power':0,'session_energy':0,'charge_time':0,'state':'A','temperature':30.5}},
 '3P22K':{'baseline':{'power':10800,'session_energy':4200.75,'charge_time':1350,'state':'C','temperature':39.25},
         'recovery':{'power':0,'session_energy':0,'charge_time':0,'state':'B','temperature':38.25}},
}
def remote_id(kind):
    assert kind in KINDS
    return 'ci-lektrico-'+kind
def voucher_for(kind):
    cfg={'endpoint':f'http://172.31.219.240:{PORT[kind]}/rpc/charger_info.get',
         'static_device_id':remote_id(kind),'interval_seconds':15,'fields':FIELDS}
    v=json.dumps({'poll_config':json.dumps(cfg,separators=(',',':')),'auth_type':'none'},separators=(',',':'))
    assert len(v.encode()) < 999
    return v
def number_for(kind):
    return 'http-'+hashlib.sha256((f'http://172.31.219.240:{PORT[kind]}/rpc/charger_info.get\0\0'+remote_id(kind)).encode()).hexdigest()[:24]
def model_fields(kind):
    assert kind in KINDS
    return [{'data_identifier':f['key'],'data_name':f['key'],'unit':f.get('unit',''),'data_type':'String' if f['key']=='state' else 'Number','read_write_flag':'R','description':'Synthetic test only'} for f in FIELDS]
def phase_write(phase):
    assert phase in ('baseline','fault','recovery')
    p=Path(os.environ['TP819_LAB_DIR']).parent/'private'/'fixture'/'state.json'
    tmp=p.with_name('state.tmp');assert p.is_file() and not tmp.exists()
    tmp.write_text(json.dumps({'phase':phase}));tmp.chmod(0o444);tmp.replace(p)
def parse_ts(x):
    if isinstance(x,bool):raise ValueError('invalid timestamp')
    if isinstance(x,(int,float)):return float(x)/1000 if abs(x)>1e11 else float(x)
    try:return parse_ts(float(x))
    except ValueError:
        d=datetime.fromisoformat(x.replace('Z','+00:00'))
        if d.tzinfo is None:raise ValueError('missing timezone')
        return d.timestamp()
