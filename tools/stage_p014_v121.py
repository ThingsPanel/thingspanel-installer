"""P014-only reviewed draft stages; never publish, create releases, change Pages or keys."""
import argparse,json,hashlib,time,subprocess,os
from pathlib import Path
from urllib.parse import urlencode
import plan_p014_v121 as plan
import stage_modbus_v103_draft as old
from build_connector_catalog import require,digest
import plugin_catalog

def review(x,receipt):
 p=plan.ROOT/'packaging/p014-v121-root-review.json';require(plan.plainsha(receipt) and digest(p)==receipt,'independent review receipt bytes drift');r=json.loads(p.read_text())
 require(r['status']=='FINAL_INDEPENDENT_REVIEW' and r['authorization']=='p014-v121-only-draft-signing' and r['lock_sha256']==digest(plan.LOCK) and r['draft_id']==x['draft']['id'] and r['candidate_source']==x['candidate']['source_commit'] and r['prior_release']==x['previous_release']['id'] and r['tag']==x['tag'],'reviewed exact draft scope mismatch')
 require(r['candidate_archive_verification_sha256']==plan.EVIDENCE['archive-verification.json'] and r['package_build_run']==52907672169 and r['final_stock_result']=='success' and r['final_stock_summary_sha256']==x['evidence']['final-stock-summary.json'],'exact package and four stock gate receipts required')
 require(str(x['draft']['id'])==os.environ.get('DRAFT'),'workflow exact draft input differs from reviewed lock')
 plan.final_stock_summary(x)
def prior(x):
 p=x['previous_release'];old.release(str(p['id']),p['tag'],p['target'],False);rows=old.matches(old.asset_inventory(str(p['id'])),p['assets'],True);require(all(rows[n]['id']==v['asset_id'] for n,v in p['assets'].items()),'prior asset IDs drift');return rows
def draft(x,revision):
 d=x['draft'];return old.release(str(d['id']),x['tag'],revision,True)
def candidate_pins(x):return {p['release_asset']:{'sha256':p['image_archive_sha256'],'size':p['image_archive_size']} for p in x['candidate']['images'].values()}
def expected_binary(x):
 names={n:p for n,p in x['previous_release']['assets'].items() if (n.endswith('.tar') or n.startswith('tp-agent-linux-')) and n not in candidate_pins(x)};require(len(names)==200,'wrong retained binary set');require(not set(names)&set(candidate_pins(x)),'unexpected collision after replacement');names.update(candidate_pins(x));require(len(names)==202,'wrong resulting binary set');return names
def verify_images(x,images):
 for n,p in expected_binary(x).items():require(digest(images/n)==p['sha256'] and (images/n).stat().st_size==p['size'],'image/Agent bytes drift '+n)
 for a in ['amd64','arm64']:plan.archive(images/x['candidate']['images'][a]['release_asset'],a,x)
def verify_out(x,bases,out,revision,trust=None):
 files=list(out.glob('catalog-*.json'));require(len(files)==4,'exact four catalogs required');require({f.name for f in out.iterdir()}==({f.name for f in files}|({f.name+'.sig' for f in files} if trust else set())),'unexpected output assets');now=json.loads(files[0].read_text())['published_at'];require(max(d['published_at'] for d in bases.values())<now<=int(time.time())+300,'invalid publication timestamp');want=plan.planned(x,bases,revision,now);require({f.name for f in files}==set(want),'catalog filenames drift')
 for f in files:
  require(json.loads(f.read_text())==want[f.name],'unsigned catalog drift '+f.name)
  if trust:plugin_catalog.load_verified(f,trust)
def live_base(x,trust):
 import tempfile
 with tempfile.TemporaryDirectory() as td:
  for n,p in x['baseline_catalogs'].items():
   for f in [n,n+'.sig']:
    b=subprocess.check_output(['curl','-fsSL','--retry','3','https://install.thingspanel.io/plugins/connectors/'+f]);require(b==(plan.BASE/f).read_bytes(),'live baseline advanced; stop concurrent publish');(Path(td)/f).write_bytes(b)
   plugin_catalog.load_verified(Path(td)/n,trust)
def prepare(x,bases,images,out,revision,trust):
 live_base(x,trust);previous=prior(x);draft(x,revision);cp=candidate_pins(x);current=old.matches(old.asset_inventory(str(x['draft']['id'])),cp,True);require(all(current[n]['id']==v['asset_id'] for n,v in x['draft']['candidate_assets'].items()),'candidate IDs drift');old.cat.safe_output(images);old.cat.safe_output(out,images);images.mkdir();out.mkdir()
 for n,p in expected_binary(x).items():old.download(current[n] if n in cp else previous[n],images/n,p)
 verify_images(x,images)
 for n,d in plan.planned(x,bases,revision,int(time.time())).items():(out/n).write_bytes(json.dumps(d,sort_keys=True,indent=1).encode())
 verify_out(x,bases,out,revision);live_base(x,trust);draft(x,revision);now_assets=old.matches(old.asset_inventory(str(x['draft']['id'])),cp,True);require(all(now_assets[n]['id']==v['asset_id'] for n,v in x['draft']['candidate_assets'].items()),'candidate IDs drift after prepare');print('PASS200 retained binaries+2 P014 replacement archives;99 other entries unchanged;4 unsigned catalogs')
def stage(x,bases,images,out,revision,trust):
 live_base(x,trust);prior(x);verify_images(x,images);verify_out(x,bases,out,revision,trust);assets={}
 for p in list(images.iterdir())+list(out.iterdir()):
  require(p.is_file() and not p.is_symlink() and p.name not in assets,'unsafe or duplicate asset');assets[p.name]={'sha256':digest(p),'size':p.stat().st_size,'path':p}
 require(len(assets)==210,'exact210 assets required');endpoint=draft(x,revision);current=old.matches(old.asset_inventory(str(x['draft']['id'])),assets,False)
 require(all(n in current and current[n]['id']==v['asset_id'] for n,v in x['draft']['candidate_assets'].items()),'original two candidate asset IDs drift')
 for n,p in sorted(assets.items()):
  if n in current:continue
  draft(x,revision);row=old.gh_json('-X','POST',endpoint+'?'+urlencode({'name':n}),'-H','Content-Type: application/octet-stream','--input',str(p['path']));old.matches({n:row},{n:p},True)
 draft(x,revision);after=old.matches(old.asset_inventory(str(x['draft']['id'])),assets,True);require(all(after[n]['id']==v['asset_id'] for n,v in x['draft']['candidate_assets'].items()),'original candidate assets changed during stage');print('PASS210 exact draft assets; no publication or Pages mutation')
def main():
 p=argparse.ArgumentParser();p.add_argument('phase',choices=['prepare','verify-unsigned','verify-signed','stage']);p.add_argument('--revision',required=True);p.add_argument('--review-receipt',required=True);p.add_argument('--trust-root',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--images',type=Path);a=p.parse_args();require(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('GITHUB_REPOSITORY')=='ThingsPanel/thingspanel-installer' and os.environ.get('GITHUB_REF')=='refs/heads/main' and os.environ.get('GITHUB_EVENT_NAME')=='workflow_dispatch' and os.environ.get('APPROVED')==a.revision==os.environ.get('GITHUB_SHA'),'exact official main manual workflow only');x=plan.lock();review(x,a.review_receipt);bases=plan.baselines(x,a.trust_root)
 if a.phase=='prepare':prepare(x,bases,a.images,a.out,a.revision,a.trust_root)
 elif a.phase=='stage':stage(x,bases,a.images,a.out,a.revision,a.trust_root)
 else:verify_out(x,bases,a.out,a.revision,a.trust_root if a.phase=='verify-signed' else None)
if __name__=='__main__':main()
