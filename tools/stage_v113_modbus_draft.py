"""Modbus-only draft staging. Actual predecessor gates and independent root draft-only review passed.
Never creates a release/tag, overwrites assets, publishes, signs or changes Pages.
"""
import argparse,hashlib,tempfile,time
from pathlib import Path
from urllib.parse import urlencode
from build_connector_catalog import require,digest
import connector_bundle
import plan_v113_modbus as plan
import stage_modbus_v103_draft as staging
import stage_v111_p059_draft as prior_stage
import replace_modbus_v103_catalog as prior
import plan_control_v106_catalog as shared
LOCK=plan.PACK/'v113-modbus-final-draft-lock.json';ROOT_RECEIPT=plan.PACK/'v113-modbus-root-draft-review.json'
# Exact independent root draft-only scope; no public release authorization.
APPROVED_DRAFT="501755422";APPROVED_LOCK="b430e1505b8539511007426c16634e22f32a9d4aea33cdf1cda50a335730e8d3";APPROVED_RECEIPT="3643636690bc9fab4fc360868140b9987bd2939f41e0e40fb7350eff25658cb0"
PREDECESSOR_RAW_RECEIPT="21a579a1355181cdfab2704265232f9884151b19f778f4fc289b33898f407810"
SOURCE_DIFF={('added',f'ci/tp819-stock-candidate/{p}') for p in ('build_combined_candidate.sh','control_probe.py','prepare_harness.py','prepare_lab_candidate.sh','probe.py','test_control_probe.py','test_verify_archive.py','verify_archive.py')}|{('added','.github/workflows/tp819-managed-combined-candidate.yml')}

def review(draft,approval):
    require(PREDECESSOR_RAW_RECEIPT is not None,'HOLD both actual P041/P011 raw default stock gates absent')
    require(LOCK.is_file() and ROOT_RECEIPT.is_file() and APPROVED_DRAFT is not None and APPROVED_LOCK is not None and APPROVED_RECEIPT is not None,'HOLD actual numeric draft/lock/independent root signing approval absent')
    l=plan.read_exact(LOCK,APPROVED_LOCK);r=plan.read_exact(ROOT_RECEIPT,APPROVED_RECEIPT);p,h=plan.prelock()
    require(set(l)=={'schema','tag','catalog_version','prelock_sha256','prior_raw_combined_receipt_sha256','draft_id','reviewed_draft_initial_target','candidate_asset_pins'} and l['schema']=='tp819-v113-modbus-final-draft-lock-v1' and l['tag']==plan.TAG and l['catalog_version']==plan.VERSION and l['prelock_sha256']==plan.PRE_SHA and l['prior_raw_combined_receipt_sha256']==PREDECESSOR_RAW_RECEIPT and type(l['draft_id']) is int and l['draft_id']>0 and str(l['draft_id'])==draft==APPROVED_DRAFT and approval==APPROVED_RECEIPT and prior.hex40(l['reviewed_draft_initial_target']),'wrong exact final lock scope')
    pins=l['candidate_asset_pins'];expected=plan.chosen(h);require(set(pins)==set(expected) and len({v['asset_id'] for v in pins.values()})==2 and all(type(v['asset_id']) is int and v['asset_id']>0 and set(v)=={'asset_id','sha256','size','state'} and v['state']=='uploaded' and {k:v[k] for k in ('sha256','size')}==expected[n] for n,v in pins.items()),'actual two candidate asset pins mismatch')
    content=hashlib.sha256(shared.jbytes(l)).hexdigest()
    require(r['schema']=='tp819-v113-modbus-root-draft-review-v1' and r['authorization']=='draft-signing-only' and r['tag']==plan.TAG and str(r['draft_id'])==draft and r['reviewed_lock_content_sha256']==content and r['prelock_sha256']==plan.PRE_SHA and r['prior_raw_combined_receipt_sha256']==PREDECESSOR_RAW_RECEIPT and r['candidate_asset_pins']==pins==r['verified_candidate_assets'] and r['verified_initial_target']==l['reviewed_draft_initial_target'] and r['market_receipt_id'] is None,'independent root review mismatch')
    return l

def verify_live_candidate(h):
    src=staging.gh_json(f'repos/{plan.REPO}/commits/{plan.SOURCE}')
    m=staging.gh_json(f'repos/{plan.REPO}/commits/{plan.MERGE}')
    require(src['sha']==plan.SOURCE and src['commit']['tree']['sha']==plan.TREE and m['sha']==plan.MERGE and m['commit']['tree']['sha']==plan.TREE and [v['sha'] for v in m['parents']]==['f8a5aebddc6df3a679cfa93fd9325d524800a336',plan.SOURCE],'actual matching source merge drift')
    compare=staging.gh_json(f'repos/{plan.REPO}/compare/{plan.SOURCE}...{plan.HEAD}')
    require(compare['status']=='ahead' and compare['merge_base_commit']['sha']==plan.SOURCE and {(f['status'],f['filename']) for f in compare['files']}==SOURCE_DIFF,'exact reviewed CI-only ancestry drift')
    for a in plan.ARCHES:
        for kind in ('proof','candidate'):
            x=h['architectures'][a][kind+'_artifact'];prior_stage.verify_live_run(plan.REPO,{'run':plan.RUN,'attempt':plan.ATTEMPT,'head_sha':plan.HEAD,'workflow':'.github/workflows/tp819-managed-combined-candidate.yml','artifact_id':x['id'],'artifact_sha256':x['sha256']})

def verify_live_prior(p):
    raw=p['baseline']['previous_raw_stock_gates'];combined=plan.read_exact(plan.PACK/'v113-v112-combined-raw-stock-proof.json',raw['combined_receipt_sha256'])
    require(raw['combined_receipt_sha256']==PREDECESSOR_RAW_RECEIPT,'wrong preceding gate')
    for j in combined['jobs'].values():prior_stage.verify_live_run(staging.REPO,{'run':raw['run'],'attempt':raw['attempt'],'head_sha':raw['head_sha'],'workflow':raw['workflow'],'artifact_id':j['artifact_id'],'artifact_sha256':j['artifact_sha256']})
    page=p['baseline']['previous_default_pages_gate'];d=staging.gh_json(f'repos/{staging.REPO}/deployments/{page["deployment"]}');require(d['id']==page['deployment'] and d['sha']==page['activation_commit'] and d['environment']=='github-pages','actual default deployment identity drift')
    status=staging.gh_json(f'repos/{staging.REPO}/deployments/{page["deployment"]}/statuses/{page["deployment_status"]}');require(status['id']==page['deployment_status'] and status['state']=='success','actual default deployment status drift')

def live_baseline(p,trust):
    with tempfile.TemporaryDirectory(prefix='tp819-v113-live-base-') as tmp:
        root=Path(tmp);pins=plan.pins(p)
        for a in plan.ARCHES:
            for s in plan.STORES:
                n=prior.catalog_name(a,s)
                for f in (n,n+'.sig'):
                    connector_bundle._download_stream(connector_bundle.DEFAULT_PAGES_BASE_URL+'/plugins/connectors/'+f,root/f,pins[f]['size']);prior.verify_asset(root/f,pins[f])
        plan.baselines(p,trust,root)

def old_assets(p):
    staging.release(str(plan.OLD_ID),plan.OLD,plan.OLD_TARGET,False)
    old=staging.matches(staging.asset_inventory(str(plan.OLD_ID)),plan.pins(p),True)
    require(all(old[n]['id']==v['asset_id'] for n,v in p['baseline']['all_prior_asset_pins'].items()),'prior numeric asset ID drift');return old

def exact_draft(draft,revision):
    require(APPROVED_DRAFT is not None and draft==APPROVED_DRAFT and prior.hex40(revision),'HOLD exact reviewed draft/revision required')
    pages=staging.gh_json('--paginate','--slurp',f'repos/{staging.REPO}/releases?per_page=100');same=[x for page in pages for x in page if x['tag_name']==plan.TAG]
    require(len(same)==1 and str(same[0]['id'])==draft,'wrong draft numeric identity');return staging.release(draft,plan.TAG,revision,True)

def candidate_ids(remote,pins):
    require(len(pins)==2 and len({v['asset_id'] for v in pins.values()})==2 and set(pins)<=set(remote) and all(remote[n]['id']==v['asset_id'] and remote[n]['digest']=='sha256:'+v['sha256'] and remote[n]['size']==v['size'] and remote[n]['state']==v['state']=='uploaded' for n,v in pins.items()),'candidate numeric asset pins drift')

def prepare(p,bases,h,l,draft,revision,images,out,trust):
    live_baseline(p,trust);old=old_assets(p);exact_draft(draft,revision)
    new=staging.matches(staging.asset_inventory(draft),plan.chosen(h),True);candidate_ids(new,l['candidate_asset_pins'])
    prior.safe_output(images);prior.safe_output(out,images);images.mkdir()
    for n,pin in sorted(plan.image_inputs(p,h).items()):staging.download(new[n] if n in new else old[n],images/n,pin)
    plan.verify_inputs(p,h,images);prior.write_unsigned(out,plan.planned(bases,h,revision,int(time.time())),images);plan.verify_output(out,bases,h,revision)
    exact_draft(draft,revision);candidate_ids(staging.matches(staging.asset_inventory(draft),plan.chosen(h),True),l['candidate_asset_pins']);print('PASS 194 retained binaries + 2 reviewed Modbus archives, 96 untouched entries, four unsigned catalogs')

def stage(p,bases,h,l,draft,revision,images,out,trust):
    old_assets(p);live_baseline(p,trust);plan.verify_inputs(p,h,images);plan.verify_output(out,bases,h,revision,trust)
    assets={}
    for d in (images,out):
        for path in d.iterdir():
            prior.regular(path);require(path.name not in assets,'duplicate output');assets[path.name]={'sha256':digest(path),'size':path.stat().st_size,'path':path}
    require(len(assets)==204,'wrong exact asset count');endpoint=exact_draft(draft,revision)
    old=staging.matches(staging.asset_inventory(draft),assets,False);candidate_ids(old,l['candidate_asset_pins'])
    for n,pin in sorted(assets.items()):
        if n in old:continue
        staging.release(draft,plan.TAG,revision,True);row=staging.gh_json('-X','POST',endpoint+'?'+urlencode({'name':n}),'-H','Content-Type: application/octet-stream','--input',str(pin['path']))
        require(row['name']==n,'uploaded unexpected name');staging.matches({n:row},{n:pin},True)
    exact_draft(draft,revision);candidate_ids(staging.matches(staging.asset_inventory(draft),assets,True),l['candidate_asset_pins']);print('PASS exact unpublished 204 asset draft; no public release or Pages')

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('phase',choices=('prepare','verify-unsigned','verify-signed','stage'))
    for key in ('trust-root','out','images'):a.add_argument('--'+key,type=Path,required=key!='images')
    for key in ('authorized-tag','draft','revision','approved-revision','review-receipt'):a.add_argument('--'+key,required=True)
    x=a.parse_args();require(x.authorized_tag==plan.TAG and x.revision==x.approved_revision,'explicit desired tag/revision required')
    l=review(x.draft,x.review_receipt);p,h=plan.prelock();bases=plan.baselines(p,x.trust_root);verify_live_candidate(h);verify_live_prior(p);live_baseline(p,x.trust_root);old_assets(p)
    # The sign job deliberately uses contents:read, which cannot enumerate private
    # drafts. Prepare and stage keep exact live private checks with their existing
    # scoped write-capable tokens; both verification modes retain exact root lock,
    # source/public/default checks, and deterministic unsigned/signed byte review.
    if x.phase in ('prepare','stage'):exact_draft(x.draft,x.revision)
    if x.phase=='prepare':require(x.images is not None,'images required');prepare(p,bases,h,l,x.draft,x.revision,x.images,x.out,x.trust_root)
    elif x.phase=='stage':require(x.images is not None,'images required');stage(p,bases,h,l,x.draft,x.revision,x.images,x.out,x.trust_root)
    else:plan.verify_output(x.out,bases,h,x.revision,x.trust_root if x.phase=='verify-signed' else None)
if __name__=='__main__':main()
