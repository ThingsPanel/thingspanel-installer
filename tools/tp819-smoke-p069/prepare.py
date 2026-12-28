"""Use P001 exact official Pages harness, add only the P069 synthetic fixture/profile."""
import pathlib,sys,subprocess,json,hashlib,shutil
source,template,root,out=map(pathlib.Path,sys.argv[1:])
here=pathlib.Path(__file__).resolve().parent
subprocess.run(['python3',str(root/'tools/tp819-smoke/prepare_harness.py'),str(source),str(root/'tools/tp819-smoke/official_bundle.py'),str(out)],check=True)
x=json.loads(template.read_text())
assert x['task_id']=='P069' and len(x['profiles'])==1
p=x['profiles'][0]; assert p['profile']=='battery-serial-guard'
cfg=p['poll_config'].copy()
assert cfg['endpoint']=='http://owner-approved.example.invalid/properties/report' and cfg['success_path']=='/sn' and len(cfg['fields'])==5
cfg.update(endpoint='http://172.31.219.240:8080/properties/report',success_value='FAKE-OWNER001',static_device_id='SYNTHETIC-P069-SERIAL')
profile={'profile':'P069_SERIAL','poll_config':cfg,'expected_remote':'SYNTHETIC-P069-SERIAL','expected':{'pack_input_power_w':340,'output_pack_power_w':90,'battery_soc_pct':57,'battery_voltage_v':49.75,'battery_pack_count':2},'legacy_thing_model':p['legacy_thing_model']}
assert len(json.dumps({'poll_config':cfg},separators=(',',':')))<=999
ci=source/'ci/v1410'
(ci/'profiles.json').write_text(json.dumps({'profiles':[profile]},indent=2)+'\n')
for f,g in [('simulator.go','simulator.go'),('bind.py','p001_bind.py'),('readback.py','readback.py')]:
    shutil.copyfile(here/f,ci/g)
s=out.read_text()
old='step actual-tenant-discovery-bind python3 "$CI/p001_bind.py"'
assert s.count(old)==1
s=s.replace(old,'''STAGE=actual-tenant-discovery-bind
note "START $STAGE"
set +e
python3 "$CI/p001_bind.py" > "$BASE/private/bind.log" 2>&1
bind_rc=$?
set -e
grep -E '^BIND_GATE (START|PASS|FAIL|CODE) (P069_SERIAL|LAB) [a-z0-9-]+( [A-Za-z0-9-]+){0,2}$' "$BASE/private/bind.log" >> "$E" || true
if ((bind_rc)); then exit "$bind_rc"; fi
grep -qx 'BIND_GATE PASS P069_SERIAL serial-mismatch' "$BASE/private/bind.log"
note "PASS $STAGE"''')
assert s.count('(T001|T007)')==1
s=s.replace('(T001|T007)','(P069_SERIAL)')
s=s.replace('PASS both fixture profiles','PASS P069 five-field serial-guard synthetic fixture profile').replace('PASS OFFICIAL SIGNED P001 PAGES INSTALL','PASS OFFICIAL SIGNED P069 FIVE-FIELD PAGES PLATFORM')
out.write_text(s)
