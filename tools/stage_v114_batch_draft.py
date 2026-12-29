"""Exact P038 add/P014 replace batch draft-only workflow; exact reviewed private draft authority only.
No release creation, publication, tag mutation, signing key handling, or Pages update.
"""
import argparse,hashlib,tempfile,time
from pathlib import Path
from urllib.parse import urlencode
from build_connector_catalog import require,digest
import connector_bundle
import plan_v114_p038_review as a
import plan_v114_p038_p014_option as o
import stage_modbus_v103_draft as staging
import stage_v111_p059_draft as proofs
import replace_modbus_v103_catalog as prior
import plan_control_v106_catalog as shared
LOCK=a.PACK/'v114-batch-final-draft-lock.json';ROOT_RECEIPT=a.PACK/'v114-batch-root-draft-review.json'
APPROVED_DRAFT='501821646';APPROVED_LOCK='1f90bd82d1d213afdde9df51f61cbcdc77c0dd205f2f36eeaeb15bbb0b8bd6df';APPROVED_RECEIPT='dbec629ba77564df3795e0e1cd99cfe95275073a43341c208c5c42eba43884d6'
RAW_PREDECESSOR='5054d0a24bbec4afd57c0464f3cde952b5be64e3f12e7a074f883f5b4869e35c'
P014_REPO='ThingsPanel/thingspanel-connector-energy-data'
P038_BUILD_DIFF={('modified','.github/workflows/acceptance-v1410.yml'),('added','.github/workflows/build-license-candidate.yml'),('modified','ci/v1410/README.md'),('modified','ci/v1410/run.sh'),('modified','ci/v1410/test_owner_stock.py'),('added','ci/verify-p038-candidate.py')}
P038_VERIFY_DIFF=P038_BUILD_DIFF|{('added','.github/workflows/verify-existing-candidate.yml')}
P014_HARNESS_DIFF={('modified','.github/workflows/build-d008-v102-candidate.yml'),('modified','ci/test_verify_d008_v102_candidate.py'),('modified','ci/v1410/README.md'),('modified','ci/verify-d008-v102-candidate.py')}
P014_SOURCE_DIFF=P014_HARNESS_DIFF|{('modified','Dockerfile'),('modified','ci/v1410/run.sh')}
def review(draft,approval):
    require(LOCK.is_file() and ROOT_RECEIPT.is_file() and APPROVED_DRAFT is not None and APPROVED_LOCK is not None and APPROVED_RECEIPT is not None,'HOLD actual numeric draft/lock/independent root signing authority absent')
    l=a.read_exact(LOCK,APPROVED_LOCK);r=a.read_exact(ROOT_RECEIPT,APPROVED_RECEIPT);pre,h,t=a.prelock();x,p,pt=o.option()
    require(set(l)=={'schema','tag','catalog_version','p038_prelock_sha256','p014_option_sha256','prior_raw_combined_receipt_sha256','draft_id','reviewed_draft_initial_target','candidate_asset_pins'} and l['schema']=='tp819-v114-batch-final-draft-lock-v1' and l['tag']==a.TAG and l['catalog_version']==a.VERSION and l['p038_prelock_sha256']==a.PRE_SHA and l['p014_option_sha256']==o.OPTION_SHA and l['prior_raw_combined_receipt_sha256']==RAW_PREDECESSOR and type(l['draft_id']) is int and l['draft_id']>0 and str(l['draft_id'])==draft==APPROVED_DRAFT and approval==APPROVED_RECEIPT and prior.hex40(l['reviewed_draft_initial_target']),'wrong exact final lock scope')
    pins=l['candidate_asset_pins'];expected=o.image_plan(pre,h,p)['candidate_inputs'];require(set(pins)==set(expected) and len(pins)==len({v['asset_id'] for v in pins.values()})==4 and all(type(v['asset_id']) is int and v['asset_id']>0 and set(v)=={'asset_id','sha256','size','state'} and v['state']=='uploaded' and {k:v[k] for k in ('sha256','size')}==expected[n] for n,v in pins.items()),'actual four candidate asset pins mismatch')
    content=hashlib.sha256(shared.jbytes(l)).hexdigest();require(r['schema']=='tp819-v114-batch-root-draft-review-v1' and r['authorization']=='draft-signing-only' and r['tag']==a.TAG and str(r['draft_id'])==draft and r['reviewed_lock_content_sha256']==content and r['p038_prelock_sha256']==a.PRE_SHA and r['p014_option_sha256']==o.OPTION_SHA and r['prior_raw_combined_receipt_sha256']==RAW_PREDECESSOR and r['candidate_asset_pins']==pins==r['verified_candidate_assets'] and r['verified_initial_target']==l['reviewed_draft_initial_target'] and r['market_receipt_id'] is None,'independent root draft review mismatch');return l

def compare(repo,source,head,allowed):
    c=staging.gh_json(f'repos/{repo}/compare/{source}...{head}');require(c['status']=='ahead' and c['merge_base_commit']['sha']==source and {(f['status'],f['filename']) for f in c['files']}==allowed,'exact source/CI path ancestry drift')
def ci(repo,run,attempt,head,workflow,artifact,zipsha):
    proofs.verify_live_run(repo,{'run':run,'attempt':attempt,'head_sha':head,'workflow':workflow,'artifact_id':artifact,'artifact_sha256':zipsha})
def verify_live_candidate(h,x):
    src=staging.gh_json(f'repos/{a.REPO}/commits/{a.SOURCE}');tech=staging.gh_json(f'repos/{a.REPO}/commits/b8b34895a72adcebff156f486307f9ca8fa2d8bd');require(src['sha']==a.SOURCE and src['commit']['tree']['sha']==tech['commit']['tree']['sha']=='cdd33c1d8fc0d156b148d95e54428d0b7d48cee5','P038 original source and technical stock equal tree')
    compare(a.REPO,a.SOURCE,'e5800f0cd7fff0576402c9573761bc0f25ef6f80',P038_BUILD_DIFF);compare(a.REPO,a.SOURCE,'e419f7aece1863323ed1eff962c0b9326f8ad746',P038_VERIFY_DIFF)
    old=staging.gh_json(f'repos/{a.REPO}/actions/runs/52432774702');require(old['head_sha']=='e5800f0cd7fff0576402c9573761bc0f25ef6f80' and old['run_attempt']==1 and old['conclusion']=='failure' and old['status']=='completed','P038 original verifier failure must remain failure')
    for key,workflow,head in [('read_only_verification_evidence','.github/workflows/verify-existing-candidate.yml','e419f7aece1863323ed1eff962c0b9326f8ad746'),('technical_acceptance_evidence','.github/workflows/acceptance-v1410.yml','b8b34895a72adcebff156f486307f9ca8fa2d8bd'),('packaged_stock_raw_evidence','.github/workflows/acceptance-v1410.yml','e419f7aece1863323ed1eff962c0b9326f8ad746'),('packaged_stock_acceptance_evidence','.github/workflows/acceptance-v1410.yml','e419f7aece1863323ed1eff962c0b9326f8ad746')]:
        q=h[key];ci(a.REPO,q['run'],q['attempt'],head,workflow,q['artifact'],q['artifact_sha256'])
    s=staging.gh_json(f'repos/{P014_REPO}/commits/{o.SOURCE}');require(s['sha']==o.SOURCE and s['commit']['tree']['sha']==o.TREE,'P014 exact source tree drift')
    compare(P014_REPO,'fa8e6341714764b6579f90f45da35b749dfb8e3c',o.SOURCE,P014_SOURCE_DIFF);compare(P014_REPO,o.SOURCE,'ae40590ccac51f7017bc585896910774490b2807',P014_HARNESS_DIFF)
    ci(P014_REPO,52438361618,1,'ae40590ccac51f7017bc585896910774490b2807','.github/workflows/build-d008-v102-candidate.yml',18109397933,'757a9db1498f12e39bc6a03ab80519730b342b522fe0151b05a8797575270af8')
    ci(P014_REPO,52431859944,1,'fa8e6341714764b6579f90f45da35b749dfb8e3c','.github/workflows/acceptance-v1410.yml',18107481723,'cbe3565ee184d2c32f27c2b230e8dbb21abca989a1d5d34b7bec866c0285bc44')
    for k in ('final_raw_stock_evidence','final_fixture_stock_evidence'):
        q=x['p014'][k];ci(P014_REPO,q['run'],q['attempt'],'ae40590ccac51f7017bc585896910774490b2807','.github/workflows/acceptance-v1410.yml',q['artifact_id'],q['artifact_zip_sha256'])
    failed=staging.gh_json(f'repos/{P014_REPO}/actions/runs/52439007707/attempts/1');require(failed['id']==52439007707 and failed['run_attempt']==1 and failed['conclusion']=='failure' and failed['status']=='completed' and failed['head_sha']=='ae40590ccac51f7017bc585896910774490b2807','P014 original failed pre-plugin attempt must remain recorded')

def verify_live_prior(pre):
    raw=pre['baseline']['raw_default_stock_receipt'];x=a.read_exact(a.PACK/'v114-v113-raw-combined-proof.json',RAW_PREDECESSOR)
    for q in x['jobs'].values():ci(raw['repository'],raw['run'],raw['attempt'],raw['head_sha'],raw['workflow'],q['artifact_id'],q['zip_sha256'])
    page=pre['baseline']['default_activation_receipt'];d=staging.gh_json(f'repos/{staging.REPO}/deployments/{page["deployment"]}');require(d['id']==page['deployment'] and d['sha']==page['activation_commit'] and d['environment']=='github-pages','actual predecessor deployment identity drift')
    s=staging.gh_json(f'repos/{staging.REPO}/deployments/{page["deployment"]}/statuses/{page["deployment_status"]}');require(s['id']==page['deployment_status'] and s['state']=='success','actual predecessor default deployment failure')
def live_baseline(pre,trust):
    with tempfile.TemporaryDirectory(prefix='tp819-v114-live-base-') as tmp:
        root=Path(tmp);pins=a.pins(pre)
        for arch in a.ARCHES:
            for store in a.STORES:
                n=prior.catalog_name(arch,store)
                for f in (n,n+'.sig'):
                    connector_bundle._download_stream(connector_bundle.DEFAULT_PAGES_BASE_URL+'/plugins/connectors/'+f,root/f,pins[f]['size']);prior.verify_asset(root/f,pins[f])
        a.baselines(pre,trust,root)
def old_assets(pre):
    staging.release(str(a.OLD_ID),a.OLD,a.OLD_TARGET,False);old=staging.matches(staging.asset_inventory(str(a.OLD_ID)),a.pins(pre),True);require(all(old[n]['id']==v['asset_id'] for n,v in pre['baseline']['all_prior_asset_pins'].items()),'prior numeric asset ID drift');return old
def exact_draft(draft,revision):
    require(APPROVED_DRAFT is not None and draft==APPROVED_DRAFT and prior.hex40(revision),'exact approved numeric draft/revision required');pages=staging.gh_json('--paginate','--slurp',f'repos/{staging.REPO}/releases?per_page=100');same=[x for pg in pages for x in pg if x['tag_name']==a.TAG];require(len(same)==1 and str(same[0]['id'])==draft,'wrong private numeric draft ID');return staging.release(draft,a.TAG,revision,True)
def candidate_ids(remote,pins):
    require(len(pins)==4 and len({v['asset_id'] for v in pins.values()})==4 and set(pins)<=set(remote) and all(remote[n]['id']==v['asset_id'] and remote[n]['digest']=='sha256:'+v['sha256'] and remote[n]['size']==v['size'] and remote[n]['state']==v['state']=='uploaded' for n,v in pins.items()),'exact four candidate asset IDs changed')
def prepare(pre,bases,h,t,p,pt,l,draft,revision,images,out,trust):
    live_baseline(pre,trust);old=old_assets(pre);exact_draft(draft,revision);plan=o.image_plan(pre,h,p);new=staging.matches(staging.asset_inventory(draft),plan['candidate_inputs'],True);candidate_ids(new,l['candidate_asset_pins']);prior.safe_output(images);prior.safe_output(out,images);images.mkdir()
    for n,pin in sorted(plan['all_image_agent_inputs'].items()):staging.download(new[n] if n in new else old[n],images/n,pin)
    o.verify_inputs(pre,h,p,images);prior.write_unsigned(out,o.planned(bases,h,t,p,pt,revision,int(time.time())),images);o.verify_output(out,bases,h,t,p,pt,revision)
    exact_draft(draft,revision);candidate_ids(staging.matches(staging.asset_inventory(draft),plan['candidate_inputs'],True),l['candidate_asset_pins']);print('PASS 194 retained binaries + 4 reviewed candidates, 96 previous entries unchanged, four unsigned catalogs')
def stage(pre,bases,h,t,p,pt,l,draft,revision,images,out,trust):
    old_assets(pre);live_baseline(pre,trust);o.verify_inputs(pre,h,p,images);o.verify_output(out,bases,h,t,p,pt,revision,trust);assets={}
    for d in (images,out):
        for f in d.iterdir():prior.regular(f);require(f.name not in assets,'duplicate file');assets[f.name]={'sha256':digest(f),'size':f.stat().st_size,'path':f}
    require(len(assets)==206,'wrong exact batch asset count');endpoint=exact_draft(draft,revision);already=staging.matches(staging.asset_inventory(draft),assets,False);candidate_ids(already,l['candidate_asset_pins'])
    for n,pin in sorted(assets.items()):
        if n in already:continue
        staging.release(draft,a.TAG,revision,True);row=staging.gh_json('-X','POST',endpoint+'?'+urlencode({'name':n}),'-H','Content-Type: application/octet-stream','--input',str(pin['path']));require(row['name']==n,'uploaded unexpected name');staging.matches({n:row},{n:pin},True)
    exact_draft(draft,revision);candidate_ids(staging.matches(staging.asset_inventory(draft),assets,True),l['candidate_asset_pins']);print('PASS exact unpublished v114 206 assets; no public publication or Pages')
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('phase',choices=('prepare','verify-unsigned','verify-signed','stage'))
    for k in ('trust-root','out','images'):parser.add_argument('--'+k,type=Path,required=k!='images')
    for k in ('authorized-tag','draft','revision','approved-revision','review-receipt'):parser.add_argument('--'+k,required=True)
    x=parser.parse_args();require(x.authorized_tag==a.TAG and x.revision==x.approved_revision,'explicit tag/revision required');l=review(x.draft,x.review_receipt);pre,h,t=a.prelock();opt,p,pt=o.option();bases=a.baselines(pre,x.trust_root,a.ROOT/'plugins/connectors');verify_live_candidate(h,opt);verify_live_prior(pre);live_baseline(pre,x.trust_root);old_assets(pre)
    # Read-only signer cannot enumerate private drafts. Prepare/stage retain exact live checks.
    if x.phase in ('prepare','stage'):exact_draft(x.draft,x.revision)
    if x.phase=='prepare':require(x.images is not None,'images required');prepare(pre,bases,h,t,p,pt,l,x.draft,x.revision,x.images,x.out,x.trust_root)
    elif x.phase=='stage':require(x.images is not None,'images required');stage(pre,bases,h,t,p,pt,l,x.draft,x.revision,x.images,x.out,x.trust_root)
    else:o.verify_output(x.out,bases,h,t,p,pt,x.revision,x.trust_root if x.phase=='verify-signed' else None)
if __name__=='__main__':main()
