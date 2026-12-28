"""Local review stage adapter for P059 v111; exact observed prelock; final root receipt and draft absent."""
import argparse,hashlib,time,re
from pathlib import Path
from urllib.parse import urlencode
# Signer-compatible plan module supplied by independent review lane.
import plan_v111_p059 as plan
import plan_v111_p059_review as plan_review
import plan_control_v106_catalog as shared_plan
import stage_modbus_v103_draft as staging
import replace_modbus_v103_catalog as prior
from build_connector_catalog import image_metadata,require,digest
import plugin_catalog,tp819_v104_catalog as v104

ROOT=Path(__file__).resolve().parents[1]
LOCK=ROOT/'packaging/v111-p059-draft-lock.json'
PRELOCK=ROOT/'packaging/v111-p059-candidate-prelock.json'
BASELINE_LOCK=ROOT/'packaging/v111-p059-baseline-lock.json'
# Actual evidence-only prelock and baseline; separate draft-only authority remains absent.
PRELOCK_SHA="480c173709ffda74f38ce83e5cfa070f304460514cebbdbf14dd535d3e3900de"
BASELINE_SHA="e84e93d5e59ab2580e4399e761e0fe84134639514566ae55f4c3fb8c107f8658"
APPROVED_RECEIPT="a990623088233626bbb1bbbecc2bb0f2a05974b662a24eaf9fde4a628cc3c6da"
APPROVED_LOCK_CONTENT="5f8bc753790bd1be4c1126e31dd20e985d854c3e0f7c247e03efdc200cdf5b64"
APPROVED_DRAFT="501359794"
REVIEWED_INITIAL_TARGET="f154e92b08a24ac9f3e6ed5d60b4f0d239ffae9a"
ROOT_PRIVATE_ASSETS_SHA="c08db9a6a09729ce0999f26be2737922e1c2a1bea2c4b668d284e80f99c8e193"
SOURCE='18c2d192e26cdb070e47ba1cd362d2953326ecac'
SOURCE_TREE='47a62e8506abacf8265be2a031ac7824f884224a'
MERGE='9e9eaff4b6b32f256318fe3e5201030cfa66535f'
MERGE_TREE='825c739c3cc96ff167e576172dde15ffa6dfb58b'
MERGE_PARENTS=['38758aa89739c26b0c341fcfa7c8e36a592cc8fd','f55e757df64cf74f8017de36232f84b75f261657']
REPO='ThingsPanel/thingspanel-connector-tinkerforge-warp-ws-local'
INDEX='ghcr.io/thingspanel/thingspanel-connector-tinkerforge-warp-ws-local@sha256:d485f4f3e3083241f0a9d2382ee112cc34be171270e9fd07e1f38ad76bf11de3'
TAG='plugin-connectors-v1.0.11'
PROOFS=[
 {'run':52351640059,'attempt':1,'head_sha':'1c9415c261feaf600a91ab29fc7e77381bacee46','workflow':'.github/workflows/build-candidate.yml','artifact_id':18074051343,'artifact_sha256':'93a003c4eeb04ded52f5647d59cba1afce1a0385323f46b4245a36efb5c3b606'},
 {'run':52348341125,'attempt':1,'head_sha':'f94274845238f0cc3794b8f52ced722adc1d85db','workflow':'.github/workflows/acceptance-v1410.yml','artifact_id':18070464875,'artifact_sha256':'24ee68f8dd9e5e97b6f6be3ce3bd112d370b42492db01003a941d89b4f9376c8'},
 {'run':52353167136,'attempt':1,'head_sha':'f55e757df64cf74f8017de36232f84b75f261657','workflow':'.github/workflows/acceptance-v1410.yml','artifact_id':18074402860,'artifact_sha256':'06a08659e8f962861271cdac4985a365ef8859597be05c7d384d989e022711b2'},
]
SOURCE_DIFF={
 ('modified','.github/workflows/build-candidate.yml'),('modified','ci/package/test_verify_candidate.py'),
 ('modified','ci/package/verify_candidate.py'),('modified','ci/package/verify_notices.sh'),
 ('modified','ci/v1410/README.md'),('modified','ci/v1410/catalog-entry.json'),
 ('modified','ci/v1410/control_after_unbind.py'),('modified','ci/v1410/control_sdk_readiness.py'),
 ('modified','ci/v1410/lab_install_p059.py'),('added','ci/v1410/package_stock_identity.py'),
 ('added','ci/v1410/packaged-candidate-receipt.json'),('modified','ci/v1410/run.sh'),
 ('added','ci/v1410/test_package_stock_identity.py'),('modified','ci/v1410/verify_running_policy.py')
}
BUILD_DIFF={('modified',n) for n in ('.github/workflows/build-candidate.yml','ci/package/test_verify_candidate.py','ci/package/verify_candidate.py','ci/package/verify_notices.sh')}

def verify_prelock():
    prior.regular(PRELOCK);prior.regular(BASELINE_LOCK)
    require(digest(PRELOCK)==PRELOCK_SHA and digest(BASELINE_LOCK)==BASELINE_SHA,'observed evidence prelock/baseline drift')
    pre=shared_plan.strict_json(PRELOCK)
    require(pre['schema']=='tp819-v111-p059-candidate-prelock-v1' and pre['baseline_lock_sha256']==BASELINE_SHA and pre['source_commit']==SOURCE and pre['source_tree']==SOURCE_TREE and pre['source_merge']=={'sha':MERGE,'tree':MERGE_TREE,'parents':MERGE_PARENTS} and pre['public_index']==INDEX and pre['proofs']==PROOFS,'exact source/package prelock drift')
    require(pre['prior_raw_stock_proofs']==[plan.RAW_STOCK[n] for n in ('P019','P045')] and pre['expected_scope']=={'candidate_archives':2,'retained_agents':2,'retained_archives':188,'total_assets':200,'unchanged_entries':94},'exact predecessor and replacement scope drift')
    return pre

def review(approval,draft):
    require(LOCK.is_file() and PRELOCK.is_file() and PRELOCK_SHA is not None and APPROVED_RECEIPT is not None and APPROVED_LOCK_CONTENT is not None and APPROVED_DRAFT is not None and REVIEWED_INITIAL_TARGET is not None,'HOLD exact final reviewed lock, receipt, raw stock gates and draft absent')
    pre=verify_prelock();l=shared_plan.strict_json(LOCK)
    require(l['schema']=='tp819-v111-p059-draft-lock-v1' and l['release_tag']==TAG and l['catalog_version']=='1.6.7' and prior.hex64(l['baseline_lock_sha256']) and l['baseline_lock_sha256']==pre['baseline_lock_sha256'] and l['candidate_prelock_sha256']==PRELOCK_SHA and str(l['draft_id'])==draft==APPROVED_DRAFT and l['reviewed_draft_initial_target']==REVIEWED_INITIAL_TARGET,'incorrect reviewed scope')
    require(approval==APPROVED_RECEIPT and l['root_review_receipt_sha256']==approval,'HOLD exact root receipt')
    receipt_path=LOCK.with_name('v111-p059-root-review.json')
    prior.verify_asset(receipt_path,{'sha256':approval,'size':l['root_review_receipt_size']});receipt=shared_plan.strict_json(receipt_path)
    content=hashlib.sha256(shared_plan.jbytes({k:v for k,v in l.items() if k not in ('root_review_receipt_sha256','root_review_receipt_size')})).hexdigest()
    require(receipt.get('schema')=='tp819-v111-p059-root-review-v1' and receipt.get('authorization')=='draft-signing-only' and receipt.get('release_tag')==TAG and receipt.get('reviewed_lock_content_sha256')==content==APPROVED_LOCK_CONTENT and receipt.get('draft_id')==l['draft_id'],'HOLD root receipt exact content/scope')
    require(pre['baseline_lock_sha256']==l['baseline_lock_sha256'] and pre['source_commit']==SOURCE and pre['source_tree']==SOURCE_TREE and pre['source_merge']=={'sha':MERGE,'tree':MERGE_TREE,'parents':MERGE_PARENTS} and pre['public_index']==INDEX and l['proofs']==pre['proofs']==PROOFS,'source/package proof drift')
    require(l['prior_raw_stock_proofs']==pre['prior_raw_stock_proofs']==receipt['prior_raw_stock_proofs'] and {v['run'] for v in pre['prior_raw_stock_proofs']}=={52363211495,52363203727},'both actual prior stock gates required')
    h,m=l['handoff'],l['manifest']
    for name,pin,obj in [('v111-p059-handoff.json',pre['handoff_sha256'],h),('v111-p059-manifest-HOLD.json',pre['manifest_sha256'],m)]:
        f=LOCK.with_name(name);prior.regular(f);require(digest(f)==pin and shared_plan.strict_json(f)==obj,'reviewed candidate bytes drift')
    require(h['task']=='P059' and h['id']==m['plugin_id']==plan.ID and h['repository']==REPO and h['version']==m['version']=='1.0.2' and h['source_commit']==SOURCE and h['source_tree']==SOURCE_TREE and h['public_index']==m['image']==INDEX and h['images']==pre['archives'] and h['template_sha256']==pre['template_sha256'] and h['source_template_sha256']==pre['source_template_sha256'] and m['license']=='Apache-2.0','candidate pins drift')
    src_template=LOCK.with_name('v111-p059-source-template.exact.json');review_template=LOCK.with_name('v111-p059-catalog-template.review-only.json')
    prior.regular(src_template);prior.regular(review_template)
    require(digest(src_template)==h['source_template_sha256'] and digest(review_template)==h['template_sha256'],'exact source/derived raw template proof drift')
    plan_review.verify_template_provenance(src_template.read_bytes(),review_template.read_bytes(),h)
    require(receipt.get('verified_production_source')==SOURCE and receipt.get('verified_source_merge')==MERGE and receipt.get('verified_build_ci')==52351640059 and receipt.get('verified_source_stock_ci')==52348341125 and receipt.get('verified_packaged_stock_ci')==52353167136 and receipt.get('verified_stock_scope')==pre['stock_scope']==h['stock_acceptance_evidence']['scope'],'HOLD exact source and derivative-only stock proof')
    pins=l['candidate_asset_pins']
    require(receipt.get('verified_initial_target')==REVIEWED_INITIAL_TARGET and receipt.get('verified_candidate_assets')==pins and set(pins)==set(chosen(h)) and len({p['asset_id'] for p in pins.values()})==2 and all(type(p['asset_id']) is int and p['asset_id']>0 and p['state']=='uploaded' and {k:p[k] for k in ('sha256','size')}==chosen(h)[n] for n,p in pins.items()),'root verified candidate asset identity drift')
    require(receipt.get('baseline_lock_sha256')==l['baseline_lock_sha256'],'root receipt baseline pin absent')
    root_private=LOCK.with_name('v111-p059-root-independent-private-assets.json')
    prior.regular(root_private)
    require(digest(root_private)==ROOT_PRIVATE_ASSETS_SHA==l['root_independent_private_assets_sha256']==receipt['root_independent_private_assets_sha256'],'root independently verified private archive proof drift')
    r=shared_plan.strict_json(root_private)
    require(r['draft_id']==l['draft_id'] and r['tag']==TAG and r['target']==REVIEWED_INITIAL_TARGET and r['actual_source']==SOURCE and r['actual_source_merge']==MERGE and r['preceding_raw_stock_gate_sha256']==plan.RAW_GATE_SHA and r['verified_assets']==pins,'root independent private archive identity drift')

    prior.regular(BASELINE_LOCK);require(digest(BASELINE_LOCK)==l['baseline_lock_sha256'],'exact baseline lock drift')
    return l

def verify_live_run(repo,proof):
    r=staging.gh_json(f'repos/{repo}/actions/runs/{proof["run"]}')
    require(r['id']==proof['run'] and r['head_sha']==proof['head_sha'] and r['path']==proof['workflow'] and r['run_attempt']==proof['attempt'] and r['status']=='completed' and r['conclusion']=='success','exact successful CI absent')
    a=staging.gh_json(f'repos/{repo}/actions/artifacts/{proof["artifact_id"]}')
    require(a['id']==proof['artifact_id'] and a['expired'] is False and a['digest']=='sha256:'+proof['artifact_sha256'] and a['workflow_run']['id']==proof['run'] and a['workflow_run']['head_sha']==proof['head_sha'],'exact CI artifact drift')

def verify_candidate_source_proofs(l):
    require(l["proofs"]==PROOFS,"exact three source/package proof set required")
    src=staging.gh_json(f'repos/{REPO}/commits/{SOURCE}')
    merge=staging.gh_json(f'repos/{REPO}/commits/{MERGE}')
    require(src['sha']==SOURCE and src['commit']['tree']['sha']==SOURCE_TREE and merge['sha']==MERGE and merge['commit']['tree']['sha']==MERGE_TREE and [p['sha'] for p in merge['parents']]==MERGE_PARENTS,'source/merged tree drift')
    for head,allow in ((MERGE,SOURCE_DIFF),(PROOFS[0]['head_sha'],BUILD_DIFF)):
        cmp=staging.gh_json(f'repos/{REPO}/compare/{SOURCE}...{head}')
        require(cmp['status']=='ahead' and cmp['merge_base_commit']['sha']==SOURCE and {(x['status'],x['filename']) for x in cmp['files']}==allow,'source ancestry or CI-only path allowlist drift')
    for p in l['proofs']:verify_live_run(REPO,p)

def live_proofs(l):
    require(l['prior_raw_stock_proofs']==[plan.RAW_STOCK[n] for n in ('P019','P045')],'both exact actual prior raw stock proofs required')
    verify_candidate_source_proofs(l)
    for p in l['prior_raw_stock_proofs']:verify_live_run(staging.REPO,p)

def verify_candidate_ids(remote,pins):
    require(len(pins)==2 and set(pins)<=set(remote) and all(remote[n]['id']==p['asset_id'] and remote[n]['digest']=='sha256:'+p['sha256'] and remote[n]['size']==p['size'] and remote[n]['state']==p['state']=='uploaded' for n,p in pins.items()),'reviewed numeric candidate asset identity changed')

def old_assets(base):
    staging.release(str(base['previous_release_id']),base['previous_tag'],base['previous_release_target'],False)
    actual=staging.matches(staging.asset_inventory(str(base['previous_release_id'])),base['previous_assets'],True)
    require(all(actual[n]['id']==pin['asset_id'] for n,pin in base['previous_assets'].items()),'baseline release asset ID changed')
    return actual

def draft_scope(draft,revision):
    require(re.fullmatch('[1-9][0-9]{0,18}',draft or '') and prior.hex40(revision),'exact numeric draft ID and revision')
    releases=staging.gh_json('--paginate','--slurp',f'repos/{staging.REPO}/releases?per_page=100')
    same=[x for page in releases for x in page if x['tag_name']==TAG]
    require(len(same)==1 and str(same[0]['id'])==draft and draft==APPROVED_DRAFT,'wrong v111 draft identity')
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
    lock=review(x.review_receipt,x.draft);base,bases=plan.base(lock_path=BASELINE_LOCK,bdir=ROOT/'plugins/connectors',trust=x.trust_root,approved_lock_sha=lock['baseline_lock_sha256'])
    gate_fields=('run','attempt','head_sha','workflow','artifact_id','artifact_sha256','acceptance_sha256','root_independent_receipt_sha256')
    gates=base['preceding_default_stock_gates']
    require(set(gates)=={'P019','P045'} and {tuple(g[k] for k in gate_fields) for g in gates.values()}=={tuple(g[k] for k in gate_fields) for g in lock['prior_raw_stock_proofs']},'preceding raw stock gate receipt drift')
    live_proofs(lock)
    h,m=lock['handoff'],lock['manifest']
    if x.phase in ('verify-unsigned','verify-signed'):verify_output(x.out,base,bases,h,m,x.revision,x.trust_root if x.phase=='verify-signed' else None)
    elif x.phase=='prepare':require(x.images is not None,'images required');prepare(base,bases,h,m,x.draft,x.revision,x.images,x.out,lock["candidate_asset_pins"])
    else:require(x.images is not None,'images required');stage(base,bases,h,m,x.draft,x.revision,x.images,x.out,x.trust_root,lock["candidate_asset_pins"])
    print('PASS exact P059 v111 draft-only '+x.phase+'; never public release or Pages')
if __name__=='__main__':main()
