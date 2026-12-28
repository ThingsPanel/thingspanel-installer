"""Review-only local proposal for exact P001 two-archive draft adapter; no execution authorized here."""
import argparse,hashlib,time,re
from pathlib import Path
from urllib.parse import urlencode
import plan_http_poll_v109 as plan
import plan_control_v106_catalog as shared_plan
import stage_modbus_v103_draft as staging
import replace_modbus_v103_catalog as prior
from build_connector_catalog import image_metadata,require,digest
import plugin_catalog,tp819_v104_catalog as v104

ROOT=Path(__file__).resolve().parents[1]
LOCK=ROOT/'packaging/http-poll-v109-draft-lock.json'
APPROVED_RECEIPT='34facdd0407504948637d9e700fe9b58846a0b04d4f4cfba6f8464ffb40d930a'
APPROVED_LOCK_CONTENT='eb4d8ce72dee7b2fec44d7307357de6500c99911ade8d07e27c3f21f3064a328'
APPROVED_DRAFT='501173590'
REVIEWED_INITIAL_TARGET='ed8bb1857bc9376387b0df0dd9d93e4179adbdb3'
PRELOCK=ROOT/'packaging/http-poll-v109-candidate-prelock.json'
PRELOCK_SHA='319b0e36c91ed6789ef9532b18a572ace83add276369ec76f7231c9601d22380'
SOURCE='00de0512b7ab19ca86ff6e1aec228653853c86d9'
REPO='ThingsPanel/thingspanel-connector-http-poll'
INDEX='ghcr.io/thingspanel/thingspanel-connector-http-poll@sha256:a5fa093f308951667188ebfae800ccaeea524e1cf44a4b9cf50973aa91d4dc9f'
TAG=plan.NEW_TAG
BUILD=52329646101
STOCK=52331587027
HARNESS='8f596ccdf6421b1e1f2177a3c2556c50c3ac9707'


def review(approval, draft):
    prior.regular(PRELOCK);require(digest(PRELOCK)==PRELOCK_SHA,'observed package lock changed')
    pre=shared_plan.strict_json(PRELOCK)
    l=shared_plan.strict_json(LOCK)
    require(l['schema']=='tp819-http-poll-v109-draft-lock-v1' and l['release_tag']==TAG and l['catalog_version']==plan.NEW_VERSION and l['baseline_lock_sha256']==plan.BASE_PIN and l['candidate_prelock_sha256']==PRELOCK_SHA and str(l['draft_id'])==draft==APPROVED_DRAFT and l['reviewed_draft_initial_target']==REVIEWED_INITIAL_TARGET,'incorrect reviewed scope')
    require(approval==APPROVED_RECEIPT and l['root_review_receipt_sha256']==approval,'HOLD exact root receipt')
    receipt_path=LOCK.with_name('http-poll-v109-root-review.json')
    prior.verify_asset(receipt_path,{'sha256':approval,'size':l['root_review_receipt_size']})
    receipt=shared_plan.strict_json(receipt_path)
    reviewed_sha=hashlib.sha256(shared_plan.jbytes({k:v for k,v in l.items() if k not in ('root_review_receipt_sha256','root_review_receipt_size')})).hexdigest()
    require(receipt.get('schema')=='tp819-http-poll-v109-root-review-v1' and receipt.get('release_tag')==TAG and receipt.get('reviewed_lock_content_sha256')==reviewed_sha==APPROVED_LOCK_CONTENT and receipt.get('authorization')=='draft-signing-only' and receipt.get('preceding_default_stock_run')==52336128481,'HOLD root approval does not bind exact lock')
    require(pre['baseline_lock_sha256']==plan.BASE_PIN and pre['source_commit']==SOURCE and pre['harness']==HARNESS and pre['public_index']==INDEX and l['proofs']==pre['proofs'],'exact proof drift')
    h,m=l['handoff'],l['manifest']
    for name,pin,obj in [('http-poll-v109-handoff.json',pre['handoff_sha256'],h),('http-poll-v109-market-manifest.json',pre['manifest_sha256'],m)]:
        f=LOCK.with_name(name);prior.regular(f);require(digest(f)==pin and shared_plan.strict_json(f)==obj,'reviewed candidate bytes drift')
    require(h['task']=='P001' and h['id']==m['plugin_id']==plan.ID and h['repository']==REPO and h['version']==m['version']=='1.1.1' and h['source_commit']==SOURCE and h['source_main_merge_commit']==pre['source_merge'] and h['tested_harness_commit']==HARNESS and h['public_index']==m['image']==INDEX and h['images']==pre['archives'] and h['template_sha256']==pre['template_sha256'] and m['license']=='Apache-2.0','candidate pins drift')
    require(receipt.get('verified_production_source')==SOURCE and receipt.get('verified_test_harness')==HARNESS and receipt.get('source_merge')==pre['source_merge'] and receipt.get('verified_stock_ci')==STOCK and receipt.get('verified_owner_ci')==52331597462,'HOLD exact source/proof approval')
    pins=l['candidate_asset_pins']
    require(receipt.get('draft_id')==l['draft_id'] and receipt.get('verified_initial_target')==REVIEWED_INITIAL_TARGET and receipt.get('verified_installer_merge')==REVIEWED_INITIAL_TARGET and receipt.get('verified_installer_pr_ci')==52340187769 and receipt.get('verified_candidate_assets')==pins,'exact reviewed numeric draft or asset receipt drift')
    require(set(pins)==set(chosen(h)) and len({p['asset_id'] for p in pins.values()})==2 and all(type(p['asset_id']) is int and p['asset_id']>0 and p['state']=='uploaded' and {k:p[k] for k in ('sha256','size')}==chosen(h)[n] for n,p in pins.items()),'invalid exact candidate asset pins')
    return l

def verify_candidate_ids(remote,pins):
    require(set(pins)<=set(remote) and all(remote[n]['id']==p['asset_id'] and remote[n]['digest']=='sha256:'+p['sha256'] and remote[n]['size']==p['size'] and remote[n]['state']==p['state']=='uploaded' for n,p in pins.items()),'reviewed numeric candidate asset identity changed')

def live_proofs(l):
    for proof in l['proofs']:
        r=staging.gh_json(f'repos/{REPO}/actions/runs/{proof["run"]}')
        require(r.get('id')==proof['run'] and r.get('head_sha')==proof['head_sha'] and r.get('path')==proof['workflow'] and r.get('run_attempt')==proof['attempt'] and r.get('status')=='completed' and r.get('conclusion')=='success','required exact successful run absent')
        a=staging.gh_json(f'repos/{REPO}/actions/artifacts/{proof["artifact_id"]}')
        require(a.get('id')==proof['artifact_id'] and a.get('expired') is False and a.get('digest')=='sha256:'+proof['artifact_sha256'] and a.get('workflow_run',{}).get('id')==proof['run'] and a.get('workflow_run',{}).get('head_sha')==proof['head_sha'],'reviewed proof artifact mismatch')

def old_assets(base):
    staging.release(str(base['previous_release_id']),base['previous_tag'],base['previous_release_target'],False)
    actual=staging.matches(staging.asset_inventory(str(base['previous_release_id'])),base['previous_assets'],True)
    require(all(actual[n]['id']==pin['asset_id'] for n,pin in base['previous_assets'].items()),'baseline release asset ID changed')
    return actual

def draft_scope(draft,revision):
    require(re.fullmatch('[1-9][0-9]{0,18}',draft or '') and prior.hex40(revision),'exact numeric draft ID and revision')
    releases=staging.gh_json('--paginate','--slurp',f'repos/{staging.REPO}/releases?per_page=100')
    same=[x for page in releases for x in page if x['tag_name']==TAG]
    require(len(same)==1 and str(same[0]['id'])==draft and draft==APPROVED_DRAFT,'wrong v109 draft identity')
    return staging.release(draft,TAG,revision,True)

def chosen(h):
    return {i['release_asset']:{'sha256':i['image_archive_sha256'],'size':i['image_archive_size']} for i in h['images'].values()}

def verify_images(base,h,images):
    plan.verify_inventory(base,h,images)
    for arch,img in h['images'].items():
        p=images/img['release_asset'];meta=image_metadata(p,arch,plan.ID,repo_tag=img['repo_tag'])
        require(all(meta[k]==img[k] for k in meta),'candidate image metadata changed')
        v104.verify_candidate_archive(h,arch,p)
        require(shared_plan.app_digest(p)==img['app_sha256'],'candidate app changed')

def verify_output(out,base,bases,h,m,revision,trust=None):
    prior.directory(out)
    names={prior.catalog_name(a,s) for a in prior.ARCHES for s in prior.STORES}
    if trust is not None:names|={n+'.sig' for n in names}
    require({p.name for p in out.iterdir()}==names,'wrong exact catalog set')
    now=shared_plan.strict_json(out/prior.catalog_name(prior.ARCHES[0],prior.STORES[0]))['published_at']
    expected=plan.plan_catalogs(base,bases,h,m,revision,now)
    for (a,s),c in expected.items():
        p=out/prior.catalog_name(a,s);prior.regular(p)
        require(p.read_bytes()==prior.render(c),'unsigned catalog bytes changed')
        if trust is not None:
            prior.regular(Path(str(p)+'.sig'));require(plugin_catalog.load_verified(p,trust)==c,'signed catalog mismatch')

def prepare(base,bases,h,m,draft,revision,images,out,pins):
    old=old_assets(base);draft_scope(draft,revision);targets=chosen(h)
    require(len(targets)==2,'exact two target arches required')
    new=staging.matches(staging.asset_inventory(draft),targets,True);verify_candidate_ids(new,pins)
    prior.safe_output(images);prior.safe_output(out,images);images.mkdir()
    for n,pin in sorted(base['previous_assets'].items()):
        if n in targets:staging.download(new[n],images/n,targets[n])
        elif n.endswith('.tar') or n.startswith('tp-agent-linux-'):staging.download(old[n],images/n,pin)
    verify_images(base,h,images)
    prior.write_unsigned(out,plan.plan_catalogs(base,bases,h,m,revision,int(time.time())),images)
    verify_output(out,base,bases,h,m,revision);draft_scope(draft,revision)
    verify_candidate_ids(staging.matches(staging.asset_inventory(draft),targets,True),pins)

def stage(base,bases,h,m,draft,revision,images,out,trust,pins):
    old_assets(base);draft_scope(draft,revision);verify_images(base,h,images)
    verify_output(out,base,bases,h,m,revision,trust);final={}
    for folder in (images,out):
        for p in folder.iterdir():
            prior.regular(p);require(p.name not in final,'duplicate asset');final[p.name]={'path':p,'size':p.stat().st_size,'sha256':digest(p)}
    require(set(final)==set(base['previous_assets']) and len(final)==200,'wrong final 200 inventory')
    current=staging.matches(staging.asset_inventory(draft),final,False)
    verify_candidate_ids(current,pins)
    for n,pin in sorted(final.items()):
        if n in current:continue
        endpoint=draft_scope(draft,revision)
        response=staging.gh_json('-X','POST',endpoint+'?'+urlencode({'name':n}),'-H','Content-Type: application/octet-stream','--input',str(pin['path']))
        require(response.get('name')==n,'uploaded name mismatch')
        staging.matches({n:response},{n:pin},True)
    draft_scope(draft,revision);verify_candidate_ids(staging.matches(staging.asset_inventory(draft),final,True),pins)

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('phase',choices=('prepare','verify-unsigned','verify-signed','stage'))
    for k in ('revision','approved-revision','authorized-tag','draft','review-receipt'):a.add_argument('--'+k,required=True)
    for k in ('images','out','trust-root'):a.add_argument('--'+k,type=Path,required=k!='images')
    x=a.parse_args();require(x.authorized_tag==TAG and x.revision==x.approved_revision and prior.hex40(x.revision),'wrong approved tag/revision')
    require(re.fullmatch('[1-9][0-9]{0,18}',x.draft),'exact numeric draft ID required')
    require(LOCK.is_file(),'HOLD missing independently approved exact final draft lock')
    lock=review(x.review_receipt,x.draft);base,bases=plan.base(bdir=ROOT/'plugins/connectors',trust=x.trust_root);live_proofs(lock)
    h,m=lock['handoff'],lock['manifest']
    if x.phase in ('verify-unsigned','verify-signed'):verify_output(x.out,base,bases,h,m,x.revision,x.trust_root if x.phase=='verify-signed' else None)
    elif x.phase=='prepare':require(x.images is not None,'images required');prepare(base,bases,h,m,x.draft,x.revision,x.images,x.out,lock["candidate_asset_pins"])
    else:require(x.images is not None,'images required');stage(base,bases,h,m,x.draft,x.revision,x.images,x.out,x.trust_root,lock["candidate_asset_pins"])
    print('PASS exact P001 v109 draft-only '+x.phase+'; never public release or Pages')
if __name__=='__main__':main()
