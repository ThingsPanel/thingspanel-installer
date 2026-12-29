"""P041 v112 append-only draft stage. Final root signing authorization and private draft absent at review."""
import argparse,hashlib,tempfile,time
from pathlib import Path
from urllib.parse import urlencode
import plan_v112_p041 as plan
import stage_modbus_v103_draft as staging
import stage_v111_p059_draft as preceding
import replace_modbus_v103_catalog as prior
import plan_control_v106_catalog as shared
import connector_bundle
from build_connector_catalog import require,digest
LOCK=plan.PACK/'v112-p041-final-draft-lock.json'
ROOT_RECEIPT=plan.PACK/'v112-p041-root-draft-review.json'
# Final numeric IDs, exact lock/root receipt pins deliberately absent until separately reviewed.
APPROVED_DRAFT="501707159"
APPROVED_LOCK="0228af83c8e5783774523772dc5c9835d6b7de0a615eb095ca912d5b38d02a04"
APPROVED_RECEIPT="10a52fee9a760a382e378e6cf6c1d5f6e471885c1f9a70a78321c1d0dcdae386"
BUILD_DIFF={('added','.github/workflows/build-license-candidate.yml'),('added','ci/verify-p041-candidate.py')}
STOCK_DIFF=BUILD_DIFF|{('modified','.github/workflows/acceptance-v1410.yml'),('modified','ci/v1410/run.sh')}
def review(draft,approval):
    require(LOCK.is_file() and ROOT_RECEIPT.is_file() and APPROVED_DRAFT is not None and APPROVED_LOCK is not None and APPROVED_RECEIPT is not None,'HOLD actual draft, final lock and independent root draft-signing authorization absent')
    l=plan.read_exact(LOCK,APPROVED_LOCK);r=plan.read_exact(ROOT_RECEIPT,APPROVED_RECEIPT)
    extra=plan.optional_p011(l)
    require(extra is not None,'combined two-add root scope requires exact P011 prelock; no single-add signer fallback')
    require(prior.hex40(l['reviewed_draft_initial_target']) and str(l['draft_id'])==draft==APPROVED_DRAFT and approval==APPROVED_RECEIPT and l['prelock_sha256']==plan.PRE_SHA and l['tag']==plan.TAG and l['catalog_version']==plan.VERSION,'wrong exact draft/review scope')
    content=hashlib.sha256(shared.jbytes(l)).hexdigest()
    require(r['schema']=='tp819-v112-p041-root-draft-review-v1' and r['authorization']=='draft-signing-only' and r['market_receipt_id'] is None and r['reviewed_lock_content_sha256']==content and r['tag']==plan.TAG and str(r['draft_id'])==draft and r['prelock_sha256']==plan.PRE_SHA and r['candidate_asset_pins']==l['candidate_asset_pins'] and r['verified_initial_target']==l['reviewed_draft_initial_target'] and r['verified_candidate_assets']==l['candidate_asset_pins'],'root draft review mismatch')
    p,h,_,_=plan.prelock();expected=plan.chosen(h,extra);pins=l['candidate_asset_pins']
    require(set(pins)==set(expected) and len({v['asset_id'] for v in pins.values()})==len(expected) and all(type(v['asset_id']) is int and v['asset_id']>0 and v['state']=='uploaded' and {k:v[k] for k in ('sha256','size')}==expected[n] for n,v in pins.items()),'reviewed actual candidate asset IDs mismatch')
    return l,extra
def verify_live_source(p,extra=None):
    src=staging.gh_json(f'repos/{plan.REPO}/commits/{plan.SOURCE}')
    require(src['sha']==plan.SOURCE and src['commit']['tree']['sha']==plan.TREE,'exact source tree drift')
    proofs=p['candidate']['live_ci_proofs'];require(len(proofs)==3,'three exact source/build/package proofs')
    for p0 in proofs:preceding.verify_live_run(plan.REPO,p0)
    for head,allow in ((proofs[1]['head_sha'],BUILD_DIFF),(proofs[2]['head_sha'],STOCK_DIFF)):
        c=staging.gh_json(f'repos/{plan.REPO}/compare/{plan.SOURCE}...{head}')
        require(c['status']=='ahead' and c['merge_base_commit']['sha']==plan.SOURCE and {(x['status'],x['filename']) for x in c['files']}==allow,'candidate source ancestry/CI-only diff drift')
    if extra is not None:
        c=extra['prelock']['candidate']
        src=staging.gh_json(f'repos/{plan.P011_REPO}/commits/{plan.P011_SOURCE}')
        require(src['sha']==plan.P011_SOURCE and src['commit']['tree']['sha']==plan.P011_TREE,'P011 exact source tree drift')
        # The original package run failed its verifier; verify and retain the actual failure,
        # never reinterpret it as success. Subsequent exact-image read-only/export/stock passes are separate.
        original=c['original_build_failure'];failed=staging.gh_json(f'repos/{plan.P011_REPO}/actions/runs/{original["run"]}')
        require(failed['head_sha']==original['head_sha'] and failed['run_attempt']==original['attempt'] and failed['status']=='completed' and failed['conclusion']=='failure','original verifier failure proof drift')
        for proof in c['live_ci_proofs']:preceding.verify_live_run(plan.P011_REPO,proof)
        initial=staging.gh_json(f'repos/{plan.P011_REPO}/commits/{c["live_ci_proofs"][0]["head_sha"]}')
        require(initial['commit']['tree']['sha']==plan.P011_TREE,'source stock tree differs from exact production tree')
        for item in c['source_proof_diffs']:
            compare=staging.gh_json(f'repos/{plan.P011_REPO}/compare/{item["base"]}...{item["head"]}')
            require(compare['status'] in ('ahead','identical') and compare['merge_base_commit']['sha']==item['base'] and {(f['status'],f['filename']) for f in compare['files']}=={(f['status'],f['filename']) for f in item['files']},'P011 exact reviewed CI/source diff drift')
def live_baseline(p,trust):
    # Same official stock Pages client used in preceding release; no fallback.
    with tempfile.TemporaryDirectory(prefix='tp819-v112-live-base-') as tmp:
        root=Path(tmp);pins=plan.pins(p)
        for a in plan.ARCHES:
            for s in plan.STORES:
                n=prior.catalog_name(a,s)
                for f in (n,n+'.sig'):
                    connector_bundle._download_stream(connector_bundle.DEFAULT_PAGES_BASE_URL+'/plugins/connectors/'+f,root/f,pins[f]['size'])
                    prior.verify_asset(root/f,pins[f])
        plan.baselines(p,trust,root)
def old_assets(p):
    staging.release(str(plan.OLD_ID),plan.OLD,plan.OLD_TARGET,False)
    old=staging.matches(staging.asset_inventory(str(plan.OLD_ID)),plan.pins(p),True)
    require(all(old[n]['id']==v['asset_id'] for n,v in p['baseline']['all_prior_asset_pins'].items()),'old numeric asset ID changed');return old
def exact_draft(draft,revision):
    require(prior.hex40(revision),'actual reviewed revision required')
    rows=staging.gh_json('--paginate','--slurp',f'repos/{staging.REPO}/releases?per_page=100')
    same=[x for page in rows for x in page if x['tag_name']==plan.TAG]
    require(len(same)==1 and str(same[0]['id'])==draft==APPROVED_DRAFT,'wrong draft identity')
    return staging.release(draft,plan.TAG,revision,True)
def candidate_ids(remote,pins):
    require(set(pins)<=set(remote) and all(remote[n]['id']==v['asset_id'] and remote[n]['digest']=='sha256:'+v['sha256'] and remote[n]['size']==v['size'] and remote[n]['state']=='uploaded' for n,v in pins.items()),'candidate asset numeric IDs drift')
def prepare(p,bases,h,template,l,draft,revision,images,out,trust,extra=None):
    live_baseline(p,trust);old=old_assets(p);exact_draft(draft,revision)
    new=staging.matches(staging.asset_inventory(draft),plan.chosen(h,extra),True);candidate_ids(new,l['candidate_asset_pins'])
    prior.safe_output(images);prior.safe_output(out,images);images.mkdir()
    for n,pin in sorted(plan.image_inputs(p,h,extra).items()):
        staging.download(new[n] if n in new else old[n],images/n,pin)
    plan.verify_inputs(p,h,images,extra)
    prior.write_unsigned(out,plan.planned(bases,h,template,revision,int(time.time()),extra),images)
    plan.verify_output(out,bases,h,template,revision,extra=extra)
    exact_draft(draft,revision);candidate_ids(staging.matches(staging.asset_inventory(draft),plan.chosen(h,extra),True),l['candidate_asset_pins'])
    print('PASS 192 exact retained binaries plus '+str(len(plan.chosen(h,extra)))+' reviewed candidate archives; four unsigned catalogs, 95 unchanged entries')
def stage(p,bases,h,template,l,draft,revision,images,out,trust,extra=None):
    old_assets(p);live_baseline(p,trust);plan.verify_inputs(p,h,images,extra);plan.verify_output(out,bases,h,template,revision,trust,extra)
    assets={}
    for directory in (images,out):
        for path in directory.iterdir():
            prior.regular(path);require(path.name not in assets,'duplicate local output')
            assets[path.name]={'sha256':digest(path),'size':path.stat().st_size,'path':path}
    require(len(assets)==202+2*(extra is not None),'expected exact additive-only asset count')
    endpoint=exact_draft(draft,revision)
    already=staging.matches(staging.asset_inventory(draft),assets,False);candidate_ids(already,l['candidate_asset_pins'])
    for n,pin in sorted(assets.items()):
        if n in already:continue
        # Never overwrite, re-verify exact unpublished draft before each existing official upload helper request.
        staging.release(draft,plan.TAG,revision,True)
        row=staging.gh_json('-X','POST',endpoint+'?'+urlencode({'name':n}),'-H','Content-Type: application/octet-stream','--input',str(pin['path']))
        require(row.get('name')==n,'uploaded asset name mismatch');staging.matches({n:row},{n:pin},True)
    exact_draft(draft,revision)
    candidate_ids(staging.matches(staging.asset_inventory(draft),assets,True),l['candidate_asset_pins'])
    print('PASS exact unpublished v112 '+str(len(assets))+' assets; reviewed append only, no public release or Pages')
def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('phase',choices=('prepare','verify-unsigned','verify-signed','stage'))
    for key in ('trust-root','out','images'):a.add_argument('--'+key,type=Path,required=key!='images')
    for key in ('authorized-tag','draft','revision','approved-revision','review-receipt'):a.add_argument('--'+key,required=True)
    x=a.parse_args();require(x.authorized_tag==plan.TAG and x.revision==x.approved_revision,'explicit tag/revision required')
    l,extra=review(x.draft,x.review_receipt);p,h,m,template=plan.prelock();bases=plan.baselines(p,x.trust_root);verify_live_source(p,extra)
    if x.phase=='prepare':require(x.images is not None,'images required');prepare(p,bases,h,template,l,x.draft,x.revision,x.images,x.out,x.trust_root,extra)
    elif x.phase=='stage':require(x.images is not None,'images required');stage(p,bases,h,template,l,x.draft,x.revision,x.images,x.out,x.trust_root,extra)
    else:plan.verify_output(x.out,bases,h,template,x.revision,x.trust_root if x.phase=='verify-signed' else None,extra)
if __name__=='__main__':main()
