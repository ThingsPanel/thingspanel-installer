"""Acquire only the exact runtime wheels and corresponding source, not executable scripts.
Rebuild clean license/metadata tree from locked artifacts; CI uses public PyPI.
"""
import hashlib, pathlib, subprocess, sys, urllib.request, email, zipfile
ROOT=pathlib.Path(__file__).resolve().parent;WHEELS=ROOT.parent.parent/'homekit-release-wheels'
WHEELS.mkdir(exist_ok=True)
subprocess.run([sys.executable,'-m','pip','download','--only-binary=:all:','--no-deps','--require-hashes','--dest',str(WHEELS),'-r',str(ROOT/'runtime-amd64-cp312.lock')],check=True)
for name,ver,digest in [('zeroconf','0.154.1','2fca3578ef75cbb4d623b35679849b7dfbb2ed956910153039354d297e1910b9'),('orjson','3.13.0','d1de5eb04485110c5da4c657e49168995d55e076b1ce60f1a042e254f4186c4f')]:
 import json
 r=json.load(urllib.request.urlopen(f'https://pypi.org/pypi/{name}/{ver}/json',timeout=20));s=next(x for x in r['urls'] if x['packagetype']=='sdist');assert s['filename']==f'{name}-{ver}.tar.gz' and s['digests']['sha256']==digest
 data=urllib.request.urlopen(s['url'],timeout=45).read();assert hashlib.sha256(data).hexdigest()==digest;(WHEELS/s['filename']).write_bytes(data)
for wheel in sorted(WHEELS.glob('*.whl')):
 with zipfile.ZipFile(wheel) as z:
  m=next(n for n in z.namelist() if n.endswith('.dist-info/METADATA'));meta=email.message_from_bytes(z.read(m));d=ROOT/'third-party'/(meta['Name']+'-'+meta['Version']);d.mkdir(parents=True,exist_ok=True)
  for n in z.namelist():
   if '.dist-info/' in n and ('/licenses/' in n or pathlib.PurePosixPath(n).name.lower().startswith(('license','copying','notice'))) and not n.endswith('/'):(d/pathlib.PurePosixPath(n).name).write_bytes(z.read(n))
  (d/'METADATA').write_bytes(z.read(m))
