"""Generate isolated P050-only script from exact previously passing lifecycle harness."""
import importlib.util,pathlib,sys
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('parent',HERE.parent/'lifecycle_v117/prepare.py')
parent=importlib.util.module_from_spec(spec);spec.loader.exec_module(parent)
def generate(source,out):
    parent.generate(source,out)
    ci=source/'ci/v1410'
    b=(ci/'p001_bind.py').read_text()
    start=b.index('for task,file,profile_name,expected in [')
    end=b.index('    persist(task,',start)
    b=b[:start]+'''task='P050'
for profile_name in ['P050_BATTERY']:
    cfg=json.loads(pathlib.Path("'''+str(HERE/'poll-config.json')+'''").read_text())
    cfg.update(endpoint='http://172.31.219.240:8080/api/v1/status',interval_seconds=10)
    profile={'legacy_thing_model':{'telemetry':[{'data_identifier':f['key'],'data_name':f['key'],'unit':f['unit'],'data_type':'Number','read_write_flag':'R','description':'Isolated synthetic fixture'} for f in cfg['fields']]}}
    expected={'house_consumption_w':600,'pv_power_w':900,'battery_power_w':-300,'soc_percent':54}
    voucher=json.dumps({'poll_config':json.dumps(cfg,separators=(',',':')),'auth_type':'none'},separators=(',',':'))
    assert len(voucher.encode())<=999
'''+b[end:]
    b=parent.once(b,"assert device.get('device_number') and device.get('protocol_config'),(task,'discovery identity incomplete')","assert device.get('device_number') and device.get('protocol_config'),(task,'discovery identity incomplete')\n    ident=json.loads(device['protocol_config']); assert ident['remote_id']=='owner-asset-alias' and ident['device_number']==device['device_number']")
    narrow=ci/'p050_stock_bind.py';assert not narrow.exists();narrow.write_text(b)
    raw=out.read_text().split('STAGE=actual-lifecycle')[0]
    raw=parent.once(raw,'lifecycle-only synthetic acceptance HOLD; no control','P050 synthetic profile acceptance HOLD; no control')
    raw=parent.once(raw,str(HERE.parent/'lifecycle_v117/simulator.go'),str(HERE/'simulator.go'))
    raw=parent.once(raw,'FIXTURE="$CI/fixtures"','FIXTURE="$BASE/private/p050-fixture"\nmkdir -m 755 "$FIXTURE"\nprintf "baseline\\n" > "$FIXTURE/phase"\nchmod 444 "$FIXTURE/phase"')
    raw+=r'''STAGE=actual-p050
note 'START actual-p050'
rc=0
env PYTHONPATH="$CI" python3 "'''+str(HERE/'acceptance.py')+r'''" "$CI/p050_stock_bind.py" > "$BASE/private/actual-p050.log" 2>&1 || rc=$?
grep -E '^PASS (stock install enabled exact 1\.1\.1|P050 (bound discovery|four current fields|four historical fields|online|required-null polled rejected|not-installed polled rejected|http503 polled rejected|existing not-installed discovery rejected|bound service-access filter|persisted probe voucher verified|persisted unbound probe|not-installed discovery rejected|unbound probe removed|recovered zero and discharge current/history/online|unbound discovery)|exact retained signed P050 synthetic stock acceptance)$' "$BASE/private/actual-p050.log" >> "$E" || true
grep -E '^FAIL_GATE P050 (existing discovery admitted not-installed|fresh discovery admitted not-installed|fresh discovery no wire request)$' "$BASE/private/actual-p050.log" >> "$E" || true
if ((rc)); then exit "$rc"; fi
note "PASS actual-p050"
'''
    assert 'stage=actual-lifecycle' not in raw.lower() and 'docker restart' not in raw and 'docker build' not in raw
    out.write_text(raw)
if __name__=='__main__':generate(*map(pathlib.Path,sys.argv[1:]))
