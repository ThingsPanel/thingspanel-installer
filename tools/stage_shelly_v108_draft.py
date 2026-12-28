"""Review-only local proposal for exact P045 two-archive draft adapter; no execution authorized here."""
import argparse,hashlib,time,re
from pathlib import Path
from urllib.parse import urlencode
import plan_shelly_v108 as plan
import plan_control_v106_catalog as shared_plan
import stage_modbus_v103_draft as staging
import replace_modbus_v103_catalog as prior
from build_connector_catalog import image_metadata,require,digest
import plugin_catalog,tp819_v104_catalog as v104

ROOT=Path(__file__).resolve().parents[1]
LOCK=ROOT/'packaging/shelly-v108-draft-lock.json' # intentionally absent before final reviewed gate
PRELOCK=ROOT/'packaging/shelly-v108-candidate-prelock.json'
PRELOCK_SHA='5e127370726b77165896867d4c55989acce21acdbd8a2c596ad8039ea3c79dde'
SOURCE='858da57e8dc9aefa92fc173d4ff7c86c75c25dde'
REPO='ThingsPanel/thingspanel-connector-shelly-local'
INDEX='ghcr.io/thingspanel/thingspanel-connector-shelly-local@sha256:4b6db89b621a1cd68d76ce06c6a1a5f9219e95642cecdd24e9a9dadb555e5a78'
TAG=plan.NEW_TAG
BUILD=52322418772
STOCK=52325903873
HARNESS='aee6fb0e6558f5c0c557c2820f327cc8680dd121'

def review(approval):
    # No provisional or null receipt can pass. Root must separately review final exact lock.
    prior.regular(PRELOCK);require(digest(PRELOCK)==PRELOCK_SHA,'observed package lock changed')
    pre=shared_plan.strict_json(PRELOCK)
    l=shared_plan.strict_json(LOCK) # missing until formal gate
    require(l['schema']=='tp819-shelly-v108-draft-lock-v1' and l['release_tag']==TAG and l['catalog_version']==plan.NEW_VERSION and l['baseline_lock_sha256']==plan.BASE_PIN and l['candidate_prelock_sha256']==PRELOCK_SHA,'wrong reviewed scope')
    require(prior.hex64(approval) and l['root_review_receipt_sha256']==approval,'HOLD exact root receipt')
    receipt_path=LOCK.with_name('shelly-v108-root-review.json')
    prior.verify_asset(receipt_path,{'sha256':approval,'size':l['root_review_receipt_size']})
    receipt=shared_plan.strict_json(receipt_path)
    reviewed_sha=hashlib.sha256(shared_plan.jbytes({k:v for k,v in l.items() if k not in ('root_review_receipt_sha256','root_review_receipt_size')})).hexdigest()
    require(receipt.get('schema')=='tp819-shelly-v108-root-review-v1' and receipt.get('release_tag')==TAG and receipt.get('reviewed_lock_content_sha256')==reviewed_sha and receipt.get('authorization')=='draft-signing-only','HOLD root receipt does not bind exact reviewed lock')
    h,m=l['handoff'],l['manifest']
    for name,pin,obj in [('shelly-v108-handoff.json',l['handoff_sha256'],h),('shelly-v108-market-manifest.json',l['manifest_sha256'],m)]:
        f=LOCK.with_name(name);prior.regular(f);require(digest(f)==pin and shared_plan.strict_json(f)==obj,'reviewed full bytes changed: '+name)
    require(h['schema']=='tp819-candidate-archive-handoff-v1' and h['task']=='P045' and h['id']==m['plugin_id']==plan.ID and h['repository']==REPO and h['version']==m['version']=='1.0.3' and h['source_commit']==SOURCE and h['public_index']==m['image']==INDEX and h.get('source_template')==pre['source_template'] and h.get('source_template_sha256')==pre['source_template_sha256'] and h['template']==pre['production_template'] and h['template_sha256']==pre['production_template_sha256'] and h['source_license_sha256']==pre['source_license_sha256'],'candidate identity drift')
    require(set(h['images'])==set(pre['archives'])==set(prior.ARCHES) and all(all(h['images'][a][k]==v for k,v in pre['archives'][a].items()) for a in prior.ARCHES),'archive pins changed')
    require(prior.hex64(l['handoff_sha256']) and prior.hex64(l['manifest_sha256']) and m['repository_url']=='https://github.com/'+REPO and m['documentation_url']==m['repository_url']+'/blob/'+SOURCE+'/README.md' and m['license']=='Apache-2.0','missing exact manifest/source')
    require(l['build_proof']==pre['build_proof'] and pre['build_proof']['run']==BUILD and pre['build_proof']['head_sha']==SOURCE,'build proof changed')
    require(h['build_evidence']['run']==BUILD and h['build_evidence']['attempt']==1 and h['build_evidence']['sha256']==pre['build_proof']['receipt_sha256'],'handoff actual build evidence changed')
    require(h['template_sha256']==hashlib.sha256(shared_plan.jbytes(h['template'])).hexdigest(),'derived production canonical digest changed')
    s=l['packaged_stock_proof']
    require(s==pre['packaged_stock_proof'] and s['run']==STOCK and s['attempt']==1 and s['head_sha']==HARNESS and s['packaged_source_commit']==SOURCE and s['workflow']=='.github/workflows/acceptance-v1410.yml' and type(s['artifact_id']) is int and prior.hex64(s['artifact_sha256']) and prior.hex64(s['receipt_sha256']) and s['public_index']==INDEX and s['runtime_contract_sha256']==hashlib.sha256(shared_plan.jbytes(h['template'])).hexdigest(),'HOLD exact packaged stock proof')
    require(s['registry_child']==h['images']['amd64']['manifest_id'] and s['registry_config']==h['images']['amd64']['image_id'],'packaged stock exact AMD64 image drift')
    e=h['stock_acceptance_evidence']
    require(e['harness_commit']==HARNESS and e['packaged_source_commit']==SOURCE and e['registry_child']==s['registry_child'] and e['registry_config']==s['registry_config'] and e['artifact_id']==s['artifact_id'] and e['artifact_digest']=='sha256:'+s['artifact_sha256'] and e['test_only_harness_changed_files']==s['test_only_harness_changed_files'],'harness vs packaged production proof drift')
    require(l['handoff_sha256']==pre['final_handoff_sha256'] and l['manifest_sha256']==pre['final_manifest_sha256'],'final handoff/manifest drift')
    require(receipt.get('verified_stock_ci')==STOCK and receipt.get('verified_stock_artifact')==s['artifact_id'] and receipt.get('verified_production_source')==SOURCE and receipt.get('verified_test_harness')==HARNESS and prior.hex40(receipt.get('source_merge')),'HOLD verified production source/harness/merge approval missing')
    require(h['stock_acceptance_evidence']['run']==STOCK and h['stock_acceptance_evidence']['attempt']==1 and h['stock_acceptance_evidence']['sha256']==s['receipt_sha256'],'handoff packaged stock evidence changed')
    return l

def live_proofs(l):
    for proof in (l['build_proof'],l['packaged_stock_proof']):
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
    require(len(same)==1 and str(same[0]['id'])==draft and draft not in ('500634821','500772058','500927283'),'wrong v108 draft identity')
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

def prepare(base,bases,h,m,draft,revision,images,out):
    old=old_assets(base);draft_scope(draft,revision);targets=chosen(h)
    require(len(targets)==2,'exact two target arches required')
    new=staging.matches(staging.asset_inventory(draft),targets,True)
    prior.safe_output(images);prior.safe_output(out,images);images.mkdir()
    for n,pin in sorted(base['previous_assets'].items()):
        if n in targets:staging.download(new[n],images/n,targets[n])
        elif n.endswith('.tar') or n.startswith('tp-agent-linux-'):staging.download(old[n],images/n,pin)
    verify_images(base,h,images)
    prior.write_unsigned(out,plan.plan_catalogs(base,bases,h,m,revision,int(time.time())),images)
    verify_output(out,base,bases,h,m,revision);draft_scope(draft,revision)
    staging.matches(staging.asset_inventory(draft),targets,True)

def stage(base,bases,h,m,draft,revision,images,out,trust):
    old_assets(base);draft_scope(draft,revision);verify_images(base,h,images)
    verify_output(out,base,bases,h,m,revision,trust);final={}
    for folder in (images,out):
        for p in folder.iterdir():
            prior.regular(p);require(p.name not in final,'duplicate asset');final[p.name]={'path':p,'size':p.stat().st_size,'sha256':digest(p)}
    require(set(final)==set(base['previous_assets']) and len(final)==200,'wrong final 200 inventory')
    current=staging.matches(staging.asset_inventory(draft),final,False)
    require(set(chosen(h))<=set(current),'both original approved archives absent')
    for n,pin in sorted(final.items()):
        if n in current:continue
        endpoint=draft_scope(draft,revision)
        response=staging.gh_json('-X','POST',endpoint+'?'+urlencode({'name':n}),'-H','Content-Type: application/octet-stream','--input',str(pin['path']))
        require(response.get('name')==n,'uploaded name mismatch')
        staging.matches({n:response},{n:pin},True)
    draft_scope(draft,revision);staging.matches(staging.asset_inventory(draft),final,True)

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('phase',choices=('prepare','verify-unsigned','verify-signed','stage'))
    for k in ('revision','approved-revision','authorized-tag','draft','review-receipt'):a.add_argument('--'+k,required=True)
    for k in ('images','out','trust-root'):a.add_argument('--'+k,type=Path,required=k!='images')
    x=a.parse_args();require(x.authorized_tag==TAG and x.revision==x.approved_revision and prior.hex40(x.revision),'wrong approved tag/revision')
    require(re.fullmatch('[1-9][0-9]{0,18}',x.draft),'exact numeric draft ID required')
    require(LOCK.is_file(),'HOLD missing independently approved exact final draft lock')
    lock=review(x.review_receipt);base,bases=plan.base(bdir=ROOT/'plugins/connectors',trust=x.trust_root);live_proofs(lock)
    h,m=lock['handoff'],lock['manifest']
    if x.phase in ('verify-unsigned','verify-signed'):verify_output(x.out,base,bases,h,m,x.revision,x.trust_root if x.phase=='verify-signed' else None)
    elif x.phase=='prepare':require(x.images is not None,'images required');prepare(base,bases,h,m,x.draft,x.revision,x.images,x.out)
    else:require(x.images is not None,'images required');stage(base,bases,h,m,x.draft,x.revision,x.images,x.out,x.trust_root)
    print('PASS exact P045 v108 draft-only '+x.phase+'; never public release or Pages')
if __name__=='__main__':main()
