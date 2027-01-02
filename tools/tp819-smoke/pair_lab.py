"""Reuse only pinned disposable platform bootstrap. No lab signing or replacement agent."""
import hashlib
import os
from pathlib import Path
import shutil
import sys
import time


def generate(source):
    raw = (source/'ci/v1410/run.sh').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == '3abb6c549347be0365f2c94cfad5bf528db1e4f557f1257a0e512bf209707ee6'
    s = raw.decode().split('# Validate the exact official AMD64 Agent binary')[0]
    assert 'PASS actual platform Web' in s and 'lab-only-key' not in s
    (source/'run-official-signed.sh').write_text(s.replace('P001 real','Connector pair real') + '''
STAGE=signed-install
PYTHONPATH="$CI" python3 "$PAIR_TOOLS/tp819-smoke/pair_lab.py" install 2>"$BASE/private/error.log" || {
  grep -E '^  File ' "$BASE/private/error.log" | cut -d, -f2,3 || true
  exit 1
}
''')


def install():
    import official_bundle as stock
    from lab_api import api, init
    d = Path(os.environ['RUNNER_TEMP'])/'pair-stock'
    trust = d/'trust.pem'
    assert trust.read_bytes() == stock.update.PLUGIN_TRUST_PEM
    key = (d/'selected').read_text()
    catalog = stock.plugin_catalog.load_verified(d/key,trust)
    assert len(catalog['plugins']) == 102 and stock.sha(d/'tp-agent-linux-amd64') == catalog['agent_sha256']
    bundle = stock._arrange_for_agent(d)
    for suffix in ['', '.sig']:
        shutil.copyfile(d/(key+suffix),bundle/'plugins'/('plugin-catalog.json'+suffix))
    assert stock.update.start_plugin_agent(Path.cwd(),trust,verified_catalog=catalog,bundle_root=bundle)
    admin, tenant = init()
    rows = api('GET','/api/v1/plugin/catalog',admin)
    print('catalog count',len(rows),flush=True)
    from pair_devices import exercise
    failures = []
    import json, subprocess
    control, = [p for p in catalog['plugins'] if p['id']=='fins']
    subprocess.run(['docker','load','-i',d/'fins-image-linux-amd64.tar'],check=True)
    for plugin in [*catalog['plugins'][-2:],control]:
        pid = plugin['id']
        image, = json.loads(subprocess.check_output(['docker','image','inspect',plugin['image_id']]))
        assert image['Id']==plugin['image_id']
        print(pid,'label keys',sorted(image['Config'].get('Labels') or {}),flush=True)
        entry, = [r for r in rows if r.get('id') == pid]
        assert entry['version'] == plugin['version'] and not entry.get('installation')
        path = '/api/v1/plugin/installs'
        row = api('POST',path,admin,{'plugin_id':pid,'config':{}},headers={'Idempotency-Key':'signed-pair-'+pid})
        for _ in range(60):
            row = api('GET',path+'/'+row['id'],admin)
            if row['state'] in ['enabled','failed','pending_config']:
                break
            time.sleep(2)
        print(pid,{k:row.get(k) for k in ('state','health','version','op_step','error_code')},flush=True)
        if row['state']!='enabled' or row['version']!=plugin['version']:
            failures.append(pid)
            continue
        if pid=='fins':
            continue
        try:
            exercise(plugin,tenant)
        except Exception as error:
            import traceback
            print(pid,'FAIL',type(error).__name__,[(f.name,f.lineno) for f in traceback.extract_tb(error.__traceback__)],flush=True)
            failures.append(pid)
    assert not failures


if __name__ == '__main__':
    if sys.argv[1]=='install':
        install()
    else:
        generate(Path(sys.argv[1]))
