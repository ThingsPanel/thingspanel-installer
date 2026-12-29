"""Offline tests on exact locked old metadata + new source/architecture pins."""
import json,pathlib,re
ROOT=pathlib.Path(__file__).resolve().parent
pins=json.loads((ROOT/'baseline-pins.json').read_text())
lock=json.loads((ROOT/'expected-lock.json').read_text())
assert pins['tag']=='plugin-connectors-v1.0.11' and pins['commit']=='457e09253880f945ea28ed414ee2d7983889eeb1'
assert set(lock)=={'broadlink-local','meross-local','mysensors-mqtt'}
assert [lock[k]['version'] for k in ('broadlink-local','meross-local','mysensors-mqtt')]==['1.1.0','1.0.0','1.1.0']
assert sum(k.endswith('-image-linux-amd64.tar') for k in pins['assets'])==95
assert sum(k.endswith('-image-linux-arm64.tar') for k in pins['assets'])==95
for name,record in lock.items():
 assert re.fullmatch('[0-9a-f]{40}',record['source_commit'])
 assert set(record['architectures'])=={'amd64','arm64'}
 evidence=json.loads((ROOT/'inputs'/f'{name}.json').read_text())
 assert evidence['index']==record['index']
 if name=='broadlink-local':
  assert record['catalog_commit']==evidence['catalog_commit'] and record['source_commit']==evidence['commit'] and record['catalog_commit']!=record['source_commit']
 for arch,m in record['architectures'].items():
  assert m['image_id']==evidence['architectures'][arch]['config']
  assert m['manifest_id']==evidence['architectures'][arch]['manifest']
  assert m['layers_verified']==5 and m['diff_ids_verified'] is True and len(m['image_archive_sha256'])==64
  assert f'{name}-image-linux-{arch}.tar' not in pins['assets']
print('PASS 190 exact existing archive asset metadata pins, 3 additions with six architecture pins; no collisions')
# Recheck signed baseline files if downloaded using the real existing official tools and actual inventory.
if (ROOT/'baseline'/'release.json').exists():
 import sys;sys.path.insert(0,str(ROOT.parent))
 import plugin_catalog
 from plugin_bundle import _release_image_name
 for arch in ('amd64','arm64'):
  for suffix in ('','-containerd'):
   name=f'catalog-linux-{arch}{suffix}.json'
   cat=plugin_catalog.load_verified(ROOT/'baseline'/name,ROOT/'baseline'/'trust-root.pem')
   assert len(cat['plugins'])==95 and not set(lock)&{entry['id'] for entry in cat['plugins']}
   for entry in cat['plugins']:
    p=pins['assets'][_release_image_name(entry['id'],arch)]
    assert p['sha256']==entry['image_archive_sha256']
    assert not entry.get('image_archive_size') or p['size']==entry['image_archive_size']
 print('PASS four real signature-verified 95-entry catalogs and all existing archive asset metadata')
