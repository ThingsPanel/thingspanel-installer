"""Generate test-only hosted stock lane from previously verified lifecycle harness."""
import importlib.util,pathlib,sys
THIS=pathlib.Path(__file__).resolve().parent
LIFECYCLE=THIS.parent/'lifecycle_v117'
def once(raw,a,b):
    assert raw.count(a)==1,a
    return raw.replace(a,b)
def generate(source,out):
    spec=importlib.util.spec_from_file_location('lifecycle_prepare',LIFECYCLE/'prepare.py')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    m.generate(source,out)
    raw=out.read_text().split('STAGE=actual-lifecycle\n')[0]
    raw=once(raw,"P001 exact signed v117 retained 1.1.1 lifecycle-only synthetic acceptance HOLD; no control","P078 Lektrico 1P7K/3P22K reuse on exact signed v117 P001 1.1.1; synthetic read only")
    raw=once(raw,str(LIFECYCLE/'simulator.go'),str(THIS/'simulator.go'))
    raw=once(raw,'FIXTURE="$CI/fixtures"','FIXTURE="$BASE/private/fixture"\nmkdir -m 755 "$FIXTURE"\nprintf \'%s\\n\' \'{"phase":"baseline"}\' > "$FIXTURE/state.json"\nchmod 444 "$FIXTURE/state.json"')
    raw+=f"""
step actual-fixture-query-guard python3 "{THIS/'guard.py'}"
step actual-p078-install env PYTHONPATH="$CI" python3 "{THIS/'install.py'}"
step actual-p078-bind env PYTHONPATH="$CI" python3 "{THIS/'bind.py'}"
step refresh-broker-scope python3 tools/scope_sync.py once --stack-dir "$PWD"
step actual-p078-readback env PYTHONPATH="$CI" python3 "{THIS/'readback.py'}"
grep -E '^PASS (1P7K|3P22K) (bound device discovery|baseline current values|missing field and 503 replies observed|incomplete/503 replies not written to current or history|recovery current values|history baseline and recovery|online state|unbound device discovery)$' "$BASE/private/actual-p078-readback.log" >> "$E"
note 'PASS P078 current/history/online/unbind on retained signed P001 1.1.1 (synthetic only)'
"""
    assert 'docker build' not in raw and 'control_dispatch' not in raw and 'actual-lifecycle' not in raw
    out.write_text(raw)
if __name__=='__main__':generate(*map(pathlib.Path,sys.argv[1:]))
