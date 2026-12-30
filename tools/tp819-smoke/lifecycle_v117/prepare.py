"""Make a test-only script from exact previous successful stock fixture. No network/engine access here."""
import hashlib,importlib.util,pathlib,sys

THIS=pathlib.Path(__file__).resolve().parent
PARENT=THIS.parent
def load():
    s=importlib.util.spec_from_file_location('parent_v109',PARENT/'prepare_v109_p001.py')
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def once(v,old,new):
    assert v.count(old)==1,old
    return v.replace(old,new)
def generate(source,out):
    parent=load()
    parent.generate(source,out)
    ci=source/'ci/v1410'
    bind=(ci/'p001_bind.py').read_text()
    old="""('T007','T007-iammeter-1p.json','Data-ch1-grid',{'active_power':-320,'energy':123.5,'return_energy':7.1})"""
    bind=once(bind,',\n    '+old,'')
    narrow=ci/'p001_lifecycle_bind.py'
    assert not narrow.exists()
    narrow.write_text(bind)
    raw=out.read_text()
    # Keep stock bootstrap, clean target, rootless fixture startup and signed Agent. No old multi-profile readback, negative CIDR reruns or test control.
    raw=raw[:raw.index('STAGE=actual-install')]
    raw=once(raw,'[[ "$(id -u)" == 0 ]]','[[ "$(id -u)" == 0 ]]\n[[ "${GITHUB_REPOSITORY:-}" == ThingsPanel/thingspanel-installer && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]')
    raw=once(raw,"note 'P001 official signed v109 DEFAULT Pages stock synthetic acceptance; control not exercised'","note 'P001 exact signed v117 retained 1.1.1 lifecycle-only synthetic acceptance HOLD; no control'")
    raw=once(raw,'SIM="$CI/simulator.go"','SIM="'+str(THIS/'simulator.go')+'"')
    raw=once(raw,'grep -Fx \'PASS stock updater default Pages verified exact v109 signed catalog/signature/Agent; 95 entries, 94 retained, on-demand image absent\'','grep -Fx \'PASS stock updater default Pages verified exact v117 signed catalog/signature/Agent; 100 entries, 99 others, on-demand image absent\'')
    # Private script logs withheld. Only fixed safe PASS/FAIL stage labels published.
    raw+=r'''STAGE=actual-lifecycle
note 'START actual-lifecycle'
rc=0
env PYTHONPATH="$CI" python3 "'''+str(THIS/'lifecycle.py')+r'''" "$CI/p001_lifecycle_bind.py" > "$BASE/private/actual-lifecycle.log" 2>&1 || rc=$?
grep -E '^PASS (stock install enabled exact 1\.1\.1|bound owner current and history from counted synthetic GET|existing binding visible under live runtime credential|normal admin disable reached configured stopped state|old generation revoked and exact Docker target stopped|old runtime bearer rejected by actual stock access-list|disabled old generation quiet request counter and unchanged owner data|same isolated Agent restarted with existing state|disabled state and old bearer denial persist across Agent restart|normal admin re-enable reached newer generation|old runtime bearer remains denied and new bearer sees same binding|same original owner device receives newer current and history|exact retained signed 1\.1\.1 synthetic disable/restart/re-enable lifecycle)$' "$BASE/private/actual-lifecycle.log" >> "$E" || true
if ((rc)); then exit "$rc"; fi
note "PASS actual-lifecycle"
'''
    assert 'source_guards' not in raw and 'control_dispatch' not in raw and 'docker build' not in raw
    out.write_text(raw)

if __name__=='__main__':
    generate(*map(pathlib.Path,sys.argv[1:]))
