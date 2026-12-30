"""Two distinct synthetic Salia 2.5.1 meter cases; no reusable template."""
import os,json,hashlib
from pathlib import Path
from datetime import datetime
KINDS=('cPH2','cPmu2-Pro')
PORT={'cPH2':18081,'cPmu2-Pro':18082}
QUERY='path=secc%2Fport0%2Fmetering&reset='
FIELDS=[
    {'key':'active_power','path':'/power/active_total/actual','scale':0.1,'unit':'W','required':True},
    {'key':'meter_energy','path':'/energy/active_total/actual','scale':0.001,'unit':'kWh','required':True},
    {'key':'current_l1','path':'/current/ac/l1/actual','scale':0.001,'unit':'A','required':True},
]
EXPECTED={
 'cPH2':{'baseline':{'active_power':5321,'meter_energy':12.456,'current_l1':7.65},
         'recovery':{'active_power':0,'meter_energy':12.457,'current_l1':0}},
 'cPmu2-Pro':{'baseline':{'active_power':10876,'meter_energy':27.123,'current_l1':15.92},
         'recovery':{'active_power':0,'meter_energy':27.124,'current_l1':0}},
}
def remote_id(kind):
    assert kind in KINDS
    return 'ci-salia-'+kind
def voucher_for(kind):
    cfg={'endpoint':f'http://172.31.219.240:{PORT[kind]}/api/?'+QUERY,
         'static_device_id':remote_id(kind),'interval_seconds':15,
         'success_path':'/meter/available','success_value':'1','timestamp_path':'/timestamp','timestamp_mode':'rfc3339',
         'freshness':{'mode':'timestamp','max_age_seconds':60},'fields':FIELDS}
    v=json.dumps({'poll_config':json.dumps(cfg,separators=(',',':')),'auth_type':'none'},separators=(',',':'))
    assert len(v.encode()) < 999
    return v
def number_for(kind):
    return 'http-'+hashlib.sha256((f'http://172.31.219.240:{PORT[kind]}/api/\0\0'+remote_id(kind)).encode()).hexdigest()[:24]
def model_fields(kind):
    assert kind in KINDS
    return [{'data_identifier':f['key'],'data_name':f['key'],'unit':f['unit'],'data_type':'Number','read_write_flag':'R','description':'Synthetic test only'} for f in FIELDS]
def phase_write(phase):
    assert phase in ('baseline','stale','recovery')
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
