"""Generate isolated P069-only script from exact previously passing lifecycle harness."""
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
    b=b[:start]+'''task='P069'
for profile_name in ['P069_BATTERY']:
    cfg=json.loads(pathlib.Path("'''+str(HERE/'poll-config.json')+'''").read_text())
    cfg.update(endpoint='http://172.31.219.240:8080/properties/report',success_value='FAKE-OWNER001',interval_seconds=10)
    profile={'legacy_thing_model':{'telemetry':[{'data_identifier':f['key'],'data_name':f['key'],'unit':f['unit'],'data_type':'Number','read_write_flag':'R','description':'Isolated synthetic fixture'} for f in cfg['fields']]}}
    expected={'pack_input_power_w':340,'output_pack_power_w':90,'battery_soc_pct':57,'battery_voltage_v':49.75,'battery_pack_count':2}
    voucher=json.dumps({'poll_config':json.dumps(cfg,separators=(',',':')),'auth_type':'none'},separators=(',',':'))
    assert len(voucher.encode())<=999
'''+b[end:]
    b=parent.once(b,"assert device.get('device_number') and device.get('protocol_config'),(task,'discovery identity incomplete')","assert device.get('device_number') and device.get('protocol_config'),(task,'discovery identity incomplete')\n    ident=json.loads(device['protocol_config']); assert ident['remote_id']=='owner-asset-alias' and ident['device_number']==device['device_number'] and 'FAKE-OWNER001' not in device['protocol_config']")
    narrow=ci/'p069_stock_bind.py';assert not narrow.exists();narrow.write_text(b)
    raw=out.read_text().split('STAGE=actual-lifecycle')[0]
    raw=parent.once(raw,'lifecycle-only synthetic acceptance HOLD; no control','P069 synthetic profile acceptance HOLD; no control')
    raw=parent.once(raw,str(HERE.parent/'lifecycle_v117/simulator.go'),str(HERE/'simulator.go'))
    raw=parent.once(raw,'FIXTURE="$CI/fixtures"','FIXTURE="$BASE/private/p069-fixture"\nmkdir -m 755 "$FIXTURE"\nprintf "baseline\\n" > "$FIXTURE/phase"\nchmod 444 "$FIXTURE/phase"')
    raw+=r'''STAGE=actual-p069
note 'START actual-p069'
rc=0
env PYTHONPATH="$CI" python3 "'''+str(HERE/'acceptance.py')+r'''" "$CI/p069_stock_bind.py" > "$BASE/private/actual-p069.log" 2>&1 || rc=$?
grep -E '^PASS (stock install enabled exact 1\.1\.1|P069 (bound discovery|five current fields independent directions|five historical fields|online|wrong serial polled rejected|existing wrong serial discovery rejected|probe service registry validated|probe create response validated|probe persisted exact tenant voucher|separate unbound probe access created|wrong serial discovery rejected|separate unbound probe access removed|missing serial polled rejected|503 polled rejected|recovered zero input nonzero output current/history/online|unbound discovery)|exact retained signed P069 synthetic stock acceptance)$' "$BASE/private/actual-p069.log" >> "$E" || true
grep -E '^FAIL_GATE P069 (existing discovery admitted wrong serial|existing discovery not connector error|fresh discovery admitted wrong serial|fresh discovery not connector error|fresh discovery no wire request)$' "$BASE/private/actual-p069.log" >> "$E" || true
if ((rc)); then exit "$rc"; fi
note "PASS actual-p069"
'''
    assert 'stage=actual-lifecycle' not in raw.lower() and 'docker restart' not in raw and 'docker build' not in raw
    out.write_text(raw)
if __name__=='__main__':generate(*map(pathlib.Path,sys.argv[1:]))
