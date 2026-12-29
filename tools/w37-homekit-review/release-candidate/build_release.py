from pathlib import Path
import hashlib,shutil,tarfile,io,gzip,json
ROOT=Path(__file__).resolve().parent.parent; HERE=ROOT/'release-candidate';OUT=ROOT.parent/'homekit-bridge-0.1.0-rc.1-amd64';WHEELS=ROOT.parent/'homekit-release-wheels'
RUNTIME=['bridge.py','companion_runtime.py','review_runtime.py','lan_discovery.py','async_bridge.py','secure_state.py','tp_telemetry.py','tp_broker.py','tls_ipc.py','ipc.py','srp_compat.py','pair_handler.py','async_pair_server.py']
if OUT.exists():shutil.rmtree(OUT)
for d in ['runtime','wheels','systemd','third-party']:(OUT/d).mkdir(parents=True,exist_ok=True)
for p in RUNTIME:shutil.copyfile(ROOT/p,OUT/'runtime'/p)
for p in ['tp-home-broker.service','tp-home-bridge.service']:shutil.copyfile(ROOT/'systemd-review'/p,OUT/'systemd'/p)
for p in ['README.md','broker.example.json','bridge.example.json','runtime-amd64-cp312.lock','install-review.sh','LICENSE']:shutil.copyfile(HERE/p,OUT/p)
shutil.copyfile(ROOT/'HAP-python-LICENSE.txt',OUT/'HAP-python-LICENSE.txt')
shutil.copytree(HERE/'third-party',OUT/'third-party',dirs_exist_ok=True)
# For this bundled LGPL library, provide complete corresponding upstream source
# and license independently of the project's own code; wheels remain replaceable.
for p in sorted(WHEELS.glob('*.whl')):shutil.copyfile(p,OUT/'wheels'/p.name)
for name in ('zeroconf-0.154.1.tar.gz','orjson-3.13.0.tar.gz'):
 source=WHEELS/name
 if not source.is_file():raise FileNotFoundError('corresponding LGPL/MPL upstream source required')
 shutil.copyfile(source,OUT/'third-party'/source.name)
if len(list((OUT/'wheels').glob('*.whl')))!=10:raise ValueError('wrong dependency set')
manifest={'id':'homekit-bridge','version':'0.1.0-rc.1','category_candidate':'northbound','pricing':'free','delivery':'separate Linux host companion','platform':'Ubuntu 24.04 amd64 / CPython 3.12','market_status':'not submitted','image':'not built or supported as stock Agent plugin','acceptance':'isolated synthetic only; physical iPhone and release integration pending','supported_accessories':['switch','light','temperature','humidity']}
(OUT/'candidate-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
(OUT/'SHA256SUMS').write_text(''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(OUT)}\n' for p in sorted(OUT.rglob('*')) if p.is_file()))
# Fixed timestamps and ownership, no hidden files or arbitrary metadata.
dest=OUT.parent/(OUT.name+'.tar.gz')
with dest.open('wb') as f,gzip.GzipFile(filename='',mode='wb',fileobj=f,mtime=0) as g,tarfile.open(fileobj=g,mode='w') as t:
 for p in sorted(OUT.rglob('*')):
  if not p.is_file():continue
  info=tarfile.TarInfo(OUT.name+'/'+p.relative_to(OUT).as_posix());info.size=p.stat().st_size;info.mtime=0;info.uid=0;info.gid=0;info.mode=0o755 if p.name=='install-review.sh' else 0o644
  with p.open('rb') as s:t.addfile(info,s)
print(dest.name,hashlib.sha256(dest.read_bytes()).hexdigest(),dest.stat().st_size)
