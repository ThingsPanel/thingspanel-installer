"""Synthetic batterX one external-PV case; not a reusable resource template."""
import os,json,hashlib
from pathlib import Path
from datetime import datetime

ROOT=Path(__file__).resolve().parent
KINDS=('external-pv',)
EXPECTED={}
for kind in KINDS:
    base={'grid_power_w':-170,'pv_local_power_w':1000,'battery_power_w':600,'soc_pct':48,'source_logtime':'2026-01-03 11:11:11','pv_total_power_w':1000}
    later={'grid_power_w':0,'pv_local_power_w':800,'battery_power_w':-400,'soc_pct':49,'source_logtime':'2026-01-03 11:11:21','pv_total_power_w':800}
    if kind=='external-pv':
        base.update(pv_external_power_w=300,pv_total_power_w=1300)
        later.update(pv_external_power_w=0)
    EXPECTED[kind]={'baseline':base,'recovery':later}
def fixture_fields(kind):
    assert kind=='external-pv'
    return json.loads((ROOT/'fixture-fields.json').read_text())
def voucher_for(kind):
    # Ordinary platform form: nested poll_config is a string and authentication
    # type is a separate form field. The lab fixture is the sole allowed host.
    cfg={'endpoint':'http://172.31.219.240:18081/api.php?get=currentstate',
         'static_device_id':'ci-batterx-'+kind,'interval_seconds':10,'fields':fixture_fields(kind)}
    v=json.dumps({'poll_config':json.dumps(cfg,separators=(',',':')),'auth_type':'none'},separators=(',',':'))
    assert len(v.encode()) < 999
    return v
def number_for(kind):
    return 'http-'+hashlib.sha256(('http://172.31.219.240:18081/api.php\0\0ci-batterx-'+kind).encode()).hexdigest()[:24]
def model_fields(kind):
    return [{'data_identifier':f['key'],'data_name':f['key'],'unit':f.get('unit',''),
             'data_type':'String' if f['key']=='source_logtime' else 'Number',
             'read_write_flag':'R','description':'Synthetic test only'} for f in fixture_fields(kind)]
def phase_write(phase):
    assert phase in ('baseline','recovery')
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
