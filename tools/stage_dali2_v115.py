"""DALI-only officially reviewed draft signing stages. Never publish or change Pages."""
import argparse,json,hashlib,time,subprocess
from pathlib import Path
from urllib.parse import urlencode
import plan_dali2_v115 as plan
import stage_modbus_v103_draft as old
from build_connector_catalog import require,digest
import plugin_catalog

def review(x,receipt):
 p=plan.ROOT/'packaging/dali2-v115-root-review.json';require(digest(p)==receipt,'independent review receipt bytes drift');r=json.loads(p.read_text());require(r['authorization']=='dali2-only-draft-signing' and r['lock_sha256']==digest(plan.LOCK) and r['draft_id']==x['draft']['id'] and r['candidate_source']==x['candidate']['source_commit'] and r['prior_release']==x['previous_release']['id'],'wrong independent reviewed scope')
def prior(x):
 p=x['previous_release'];old.release(str(p['id']),p['tag'],p['target'],False);rows=old.matches(old.asset_inventory(str(p['id'])),p['assets'],True);require(all(rows[n]['id']==v['asset_id'] for n,v in p['assets'].items()),'prior asset IDs drift');return rows
def draft(x,revision):
 d=x['draft'];return old.release(str(d['id']),x['tag'],revision,True)
def candidate_pins(x):return {p['release_asset']:{'sha256':p['image_archive_sha256'],'size':p['image_archive_size']} for p in x['candidate']['images'].values()}
def expected_binary(x):
 names={n:p for n,p in x['previous_release']['assets'].items() if n.endswith('.tar') or n.startswith('tp-agent-linux-')};require(len(names)==198,'wrong binary set');names.update(candidate_pins(x));return names
def verify_images(x,images):
 for n,p in expected_binary(x).items():require(digest(images/n)==p['sha256'] and (images/n).stat().st_size==p['size'],'image/Agent bytes drift '+n)
 for a in ['amd64','arm64']:plan.archive(images/x['candidate']['images'][a]['release_asset'],a,x)
def verify_out(x,bases,out,revision,trust=None):
 files=list(out.glob('catalog-*.json'));require(len(files)==4,'exact four catalogs required');now=json.loads(files[0].read_text())['published_at'];require(max(d['published_at'] for d in bases.values())<=now<=int(time.time())+300,'invalid publication timestamp');want=plan.planned(x,bases,revision,now);require({f.name for f in files}==set(want),'catalog filenames drift')
 for f in files:
  require(json.loads(f.read_text())==want[f.name],'unsigned catalog drift '+f.name)
  if trust:plugin_catalog.load_verified(f,trust)
def live_base(x,trust):
 import tempfile
 with tempfile.TemporaryDirectory() as td:
  for n,p in x['baseline_catalogs'].items():
   for f in [n,n+'.sig']:
    b=subprocess.check_output(['curl','-fsSL','--retry','3','https://install.thingspanel.io/plugins/connectors/'+f]);require(b==(plan.PACK/f).read_bytes(),'live baseline advanced; stop concurrent publish');(Path(td)/f).write_bytes(b)
   plugin_catalog.load_verified(Path(td)/n,trust)
def prepare(x,bases,images,out,revision,trust):
 live_base(x,trust);previous=prior(x);draft(x,revision);cp=candidate_pins(x);current=old.matches(old.asset_inventory(str(x['draft']['id'])),cp,True);require(all(current[n]['id']==v['asset_id'] for n,v in x['draft']['candidate_assets'].items()),'candidate IDs drift');old.cat.safe_output(images);old.cat.safe_output(out,images);images.mkdir();out.mkdir()
 for n,p in expected_binary(x).items():old.download(current[n] if n in cp else previous[n],images/n,p)
 verify_images(x,images)
 for n,d in plan.planned(x,bases,revision,int(time.time())).items():(out/n).write_bytes(json.dumps(d,sort_keys=True,indent=1).encode())
 verify_out(x,bases,out,revision);live_base(x,trust);print('PASS196 retained binaries+2 DALI archives;97 other entries unchanged;4 unsigned catalogs')
def stage(x,bases,images,out,revision,trust):
 live_base(x,trust);prior(x);verify_images(x,images);verify_out(x,bases,out,revision,trust);assets={}
 for p in list(images.iterdir())+list(out.iterdir()):
  require(p.is_file() and not p.is_symlink(),'unsafe asset');assets[p.name]={'sha256':digest(p),'size':p.stat().st_size,'path':p}
 require(len(assets)==206,'exact206 assets required');endpoint=draft(x,revision);current=old.matches(old.asset_inventory(str(x['draft']['id'])),assets,False)
 for n,p in sorted(assets.items()):
  if n in current:continue
  draft(x,revision);row=old.gh_json('-X','POST',endpoint+'?'+urlencode({'name':n}),'-H','Content-Type: application/octet-stream','--input',str(p['path']));old.matches({n:row},{n:p},True)
 draft(x,revision);old.matches(old.asset_inventory(str(x['draft']['id'])),assets,True);print('PASS206 exact draft assets; no publication or Pages mutation')
def main():
 p=argparse.ArgumentParser();p.add_argument('phase',choices=['prepare','verify-unsigned','verify-signed','stage']);p.add_argument('--revision',required=True);p.add_argument('--review-receipt',required=True);p.add_argument('--trust-root',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--images',type=Path);a=p.parse_args();x=plan.lock();review(x,a.review_receipt);bases=plan.baselines(x,a.trust_root)
 if a.phase=='prepare':prepare(x,bases,a.images,a.out,a.revision,a.trust_root)
 elif a.phase=='stage':stage(x,bases,a.images,a.out,a.revision,a.trust_root)
 else:verify_out(x,bases,a.out,a.revision,a.trust_root if a.phase=='verify-signed' else None)
if __name__=='__main__':main()
