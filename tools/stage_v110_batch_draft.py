"""Exact P019 + P045 draft-only adapter review; no final lock or approval is provided here."""
import argparse,hashlib,time,re
from pathlib import Path
from urllib.parse import urlencode
import plan_v110_batch as plan
import plan_control_v106_catalog as shared
import stage_modbus_v103_draft as staging
import replace_modbus_v103_catalog as prior
from build_connector_catalog import image_metadata,require,digest
import plugin_catalog,tp819_v104_catalog as v104

ROOT=Path(__file__).resolve().parents[1]
LOCK=ROOT/'packaging/v110-batch-draft-lock.json'
PRELOCK=ROOT/'packaging/v110-batch-candidate-prelock.json'
PRELOCK_SHA='621183c6eae92bc66637130cab4974d9a28a89e32b1321ddee9d3aa62debc171'
APPROVED_RECEIPT='dbf204ad86b0f752167030cc9b54d0716feeac92f4c893dbd4a040d076e1f4b0'
APPROVED_LOCK_CONTENT='de6ef5ea4144f66efa2a27567e3f2089f4cd60f7f00bb55fabe0cdff66768699'
APPROVED_DRAFT='501276932'
REVIEWED_INITIAL_TARGET='838f557a7eb9b78c82326d2b67f9b6cdf9ab2eb2'
ROOT_ASSET_PROOF_SHA='20d1476af30c49eb2a82c3b915473915286389f6ca0f4f7d8df4b576e0caf345'
TAG=plan.NEW_TAG

def read_pinned(path,sha):
    prior.regular(path);require(prior.hex64(sha) and digest(path)==sha,'candidate reviewed byte pin changed')
    return shared.strict_json(path)

def review(approval,draft):
    # Exact reviewed lock and receipt only; dispatch requires separate authorization.
    require(LOCK.is_file() and PRELOCK.is_file(),'HOLD missing exact reviewed batch lock/prelock')
    l=shared.strict_json(LOCK)
    require(l['schema']=='tp819-v110-batch-draft-lock-v1' and l['release_tag']==TAG and l['catalog_version']==plan.NEW_VERSION and l['baseline_lock_sha256']==plan.BASE_PIN and str(l['draft_id'])==draft==APPROVED_DRAFT and l['reviewed_draft_initial_target']==REVIEWED_INITIAL_TARGET,'wrong reviewed draft scope')
    require(approval==APPROVED_RECEIPT and l['root_review_receipt_sha256']==approval,'HOLD exact root approval')
    receipt_path=LOCK.with_name('v110-batch-root-review.json')
    prior.verify_asset(receipt_path,{'sha256':approval,'size':l['root_review_receipt_size']})
    receipt=shared.strict_json(receipt_path)
    content_sha=hashlib.sha256(shared.jbytes({k:v for k,v in l.items() if k not in ('root_review_receipt_sha256','root_review_receipt_size')})).hexdigest()
    require(receipt.get('schema')=='tp819-v110-batch-root-review-v1' and receipt.get('authorization')=='draft-signing-only' and receipt.get('release_tag')==TAG and receipt.get('reviewed_lock_content_sha256')==content_sha==APPROVED_LOCK_CONTENT and receipt.get('draft_id')==l['draft_id'] and receipt.get('preceding_default_stock_run')==52349064481,'HOLD root receipt does not bind exact scope')
    require(l['candidate_prelock_sha256']==PRELOCK_SHA,'wrong exact batch candidate prelock')
    pre=read_pinned(PRELOCK,PRELOCK_SHA)
    require(pre.get('schema')=='tp819-v110-batch-prelock-v1' and pre.get('baseline_lock_sha256')==plan.BASE_PIN and set(pre['targets'])==set(l['reviewed'])==set(receipt['verified_targets'])==plan.SCOPE,'both candidate reviews required')
    for name,row in l['reviewed'].items():
        prefix=plan.TASKS[name].lower()
        pin=pre['targets'][name]
        target_pre=read_pinned(LOCK.with_name('v110-'+prefix+'-prelock.json'),pin['target_prelock_sha256'])
        h=read_pinned(LOCK.with_name('v110-'+prefix+'-handoff.json'),target_pre['handoff_sha256'])
        m=read_pinned(LOCK.with_name('v110-'+prefix+'-manifest-HOLD.json'),target_pre['manifest_sha256'])
        require(row=={'prelock':target_pre,'handoff':h,'manifest':m},'exact target input drift')
        require(target_pre['baseline_lock_sha256']==plan.BASE_PIN,'target baseline drift')
        if name=='homematic-local':
            tree=read_pinned(LOCK.with_name('v110-p019-source-merge-tree.json'),target_pre['source_merge_receipt_sha256'])
            require(tree==target_pre['source_merge'],'P019 exact source merge tree receipt drift')
            read_pinned(LOCK.with_name('v110-p019-source-pr-merged.json'),target_pre['source_pr_merge_receipt_sha256'])
            docs=read_pinned(LOCK.with_name('v110-p019-source-merged-market-HOLD-receipt.json'),target_pre['source_merged_market_hold_receipt_sha256'])
            require(docs['manifest_sha256']==target_pre['manifest_sha256'] and docs['source_merge']==tree['sha'] and docs['documentation_url']==m['documentation_url'],'P019 reviewed docs receipt drift')
        else:
            merge=read_pinned(LOCK.with_name('v110-p045-source-merge-receipt.json'),target_pre['source_merge_receipt_sha256'])
            post=read_pinned(LOCK.with_name('v110-p045-handoff-postmerge.json'),target_pre['postmerge_handoff_sha256'])
            require(merge['main_merge_commit']==target_pre['source_merge']['sha'] and merge['main_merge_tree']==target_pre['source_merge']['tree'] and merge['parents']==target_pre['source_merge']['parents'] and merge['market_manifest_ready_HOLD_sha256']==target_pre['manifest_sha256'] and merge['immutable_public_docs']['README.md']['url']==m['documentation_url'] and post['images']==h['images'] and post['source_commit']==h['source_commit'],'P045 exact source/manifest/postmerge archive receipt drift')
        q=h['packaged_stock_acceptance_evidence']
        require(any(x['run']==q['run'] and x['artifact_id']==q['artifact_id'] and 'sha256:'+x['artifact_sha256']==q['artifact_digest'] and x['head_sha']==h['source_commit'] for x in target_pre['proofs']),'packaged source evidence drift')
        rr=receipt['verified_targets'][name]
        require(rr['source_commit']==target_pre['source_commit'] and rr['source_merge']==target_pre['source_merge'] and rr['proofs']==target_pre['proofs'] and rr['stock_scope']==target_pre['stock_scope'] and rr['catalog_display_only']==target_pre['catalog_display_only'],'target root review drift')
    targets=plan.target_pins(l['reviewed']);pins=l['candidate_asset_pins']
    require(receipt.get('verified_candidate_assets')==pins and receipt.get('verified_initial_target')==l['reviewed_draft_initial_target'] and set(pins)==set(targets) and len({v['asset_id'] for v in pins.values()})==4,'exact four asset ID receipt absent')
    require(all(type(p['asset_id']) is int and p['asset_id']>0 and p['state']=='uploaded' and {k:p[k] for k in ('sha256','size')}==targets[n] for n,p in pins.items()),'numeric candidate asset pins drift')
    require(receipt['root_independent_asset_receipt_sha256']==l['root_independent_asset_receipt_sha256']==ROOT_ASSET_PROOF_SHA and receipt['verified_installer_merge']==REVIEWED_INITIAL_TARGET and receipt['verified_installer_tree']=='837a6e85b42ba274257fb32308e7a084d9b02adf' and receipt['verified_installer_pr_ci']==52354815983,'independent root evidence drift')
    root=read_pinned(LOCK.with_name('v110-batch-root-verified-assets.json'),ROOT_ASSET_PROOF_SHA)
    require(root['draft_id']==l['draft_id'] and root['target']==REVIEWED_INITIAL_TARGET and root['release_tag']==TAG and root['verified_assets']==pins and root['prior_default_all8_bytes_verified'] is True and root['prior_v109_all200_metadata_verified'] is True and root['preceding_default_stock_run']==52349064481 and root['source_merge_pr54_tree']==receipt['verified_installer_tree'],'root verified private asset receipt mismatch')
    require(root['sources']=={plan.TASKS[name].lower():{'index':row['prelock']['public_index'],'source':row['prelock']['source_commit']} for name,row in l['reviewed'].items()},'root verified source index mismatch')
    require(l['expected_scope']==pre['expected_scope']=={'unchanged_entries':93,'retained_archives':186,'retained_agents':2,'candidate_archives':4,'total_assets':200},'wrong batch expected inventory')
    return l

def live_proofs(l):
    for name,row in l['reviewed'].items():
        h=row['handoff'];pre=row['prelock'];repo=h['repository'];sm=pre['source_merge'];source=pre['source_commit']
        rs=staging.gh_json(f'repos/{repo}/commits/{source}')
        rm=staging.gh_json(f'repos/{repo}/commits/{sm["sha"]}')
        require(rs['sha']==source and rs['commit']['tree']['sha']==sm['tree'] and rm['sha']==sm['sha'] and rm['commit']['tree']['sha']==sm['tree'] and [p['sha'] for p in rm['parents']]==sm['parents'],'exact merged source tree changed')
        require(len(pre['proofs'])>=2 and len({v['run'] for v in pre['proofs']})==len(pre['proofs']),'distinct exact build/stock proof required')
        for proof in pre['proofs']:
            r=staging.gh_json(f'repos/{repo}/actions/runs/{proof["run"]}')
            require(r.get('id')==proof['run'] and r.get('head_sha')==proof['head_sha'] and r.get('path')==proof['workflow'] and r.get('run_attempt')==proof['attempt'] and r.get('status')=='completed' and r.get('conclusion')=='success','required exact successful run absent')
            a=staging.gh_json(f'repos/{repo}/actions/artifacts/{proof["artifact_id"]}')
            require(a.get('id')==proof['artifact_id'] and a.get('expired') is False and a.get('digest')=='sha256:'+proof['artifact_sha256'] and a.get('workflow_run',{}).get('id')==proof['run'] and a.get('workflow_run',{}).get('head_sha')==proof['head_sha'],'reviewed proof artifact mismatch')

def verify_candidate_ids(remote,pins):
    require(len(pins)==4 and set(pins)<=set(remote) and all(remote[n]['id']==p['asset_id'] and remote[n]['digest']=='sha256:'+p['sha256'] and remote[n]['size']==p['size'] and remote[n]['state']==p['state']=='uploaded' for n,p in pins.items()),'reviewed numeric candidate asset identity changed')

def old_assets(base):
    staging.release(str(base['previous_release_id']),base['previous_tag'],base['previous_release_target'],False)
    actual=staging.matches(staging.asset_inventory(str(base['previous_release_id'])),base['previous_assets'],True)
    require(all(actual[n]['id']==pin['asset_id'] for n,pin in base['previous_assets'].items()),'baseline release asset ID changed')
    return actual

def draft_scope(draft,revision):
    require(re.fullmatch('[1-9][0-9]{0,18}',draft or '') and prior.hex40(revision),'exact numeric draft ID and revision')
    releases=staging.gh_json('--paginate','--slurp',f'repos/{staging.REPO}/releases?per_page=100')
    same=[x for page in releases for x in page if x['tag_name']==TAG]
    require(len(same)==1 and str(same[0]['id'])==draft and draft==APPROVED_DRAFT,'wrong v110 draft identity')
    return staging.release(draft,TAG,revision,True)

def verify_images(base,reviewed,images):
    plan.verify_inventory(base,reviewed,images)
    for name,row in reviewed.items():
        h=row['handoff']
        for arch,img in h['images'].items():
            p=images/img['release_asset'];meta=image_metadata(p,arch,name,repo_tag=img['repo_tag'])
            require(all(meta[k]==img[k] for k in meta),'candidate image metadata changed')
            v104.verify_candidate_archive(h,arch,p)
            require(shared.app_digest(p)==img['app_sha256'],'candidate app changed')

def verify_output(out,base,bases,reviewed,revision,trust=None):
    prior.directory(out);names={prior.catalog_name(a,s) for a in prior.ARCHES for s in prior.STORES}
    if trust is not None:names|={n+'.sig' for n in names}
    require({p.name for p in out.iterdir()}==names,'wrong exact catalog set')
    now=shared.strict_json(out/prior.catalog_name(prior.ARCHES[0],prior.STORES[0]))['published_at']
    for (a,s),c in plan.plan_catalogs(base,bases,reviewed,revision,now).items():
        p=out/prior.catalog_name(a,s);prior.regular(p)
        require(p.read_bytes()==prior.render(c),'unsigned catalog bytes changed')
        if trust is not None:
            prior.regular(Path(str(p)+'.sig'));require(plugin_catalog.load_verified(p,trust)==c,'signed catalog mismatch')

def prepare(base,bases,reviewed,draft,revision,images,out,pins):
    old=old_assets(base);draft_scope(draft,revision);targets=plan.target_pins(reviewed)
    new=staging.matches(staging.asset_inventory(draft),targets,True);verify_candidate_ids(new,pins)
    prior.safe_output(images);prior.safe_output(out,images);images.mkdir()
    for n,pin in sorted(base['previous_assets'].items()):
        if n in targets:staging.download(new[n],images/n,targets[n])
        elif n.endswith('.tar') or n.startswith('tp-agent-linux-'):staging.download(old[n],images/n,pin)
    verify_images(base,reviewed,images)
    prior.write_unsigned(out,plan.plan_catalogs(base,bases,reviewed,revision,int(time.time())),images)
    verify_output(out,base,bases,reviewed,revision);draft_scope(draft,revision)
    verify_candidate_ids(staging.matches(staging.asset_inventory(draft),targets,True),pins)

def stage(base,bases,reviewed,draft,revision,images,out,trust,pins):
    old_assets(base);draft_scope(draft,revision);verify_images(base,reviewed,images)
    verify_output(out,base,bases,reviewed,revision,trust);final={}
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
        require(response.get('name')==n,'uploaded name mismatch');staging.matches({n:response},{n:pin},True)
    draft_scope(draft,revision);verify_candidate_ids(staging.matches(staging.asset_inventory(draft),final,True),pins)

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('phase',choices=('prepare','verify-unsigned','verify-signed','stage'))
    for k in ('revision','approved-revision','authorized-tag','draft','review-receipt'):a.add_argument('--'+k,required=True)
    for k in ('images','out','trust-root'):a.add_argument('--'+k,type=Path,required=k!='images')
    x=a.parse_args();require(x.authorized_tag==TAG and x.revision==x.approved_revision and prior.hex40(x.revision),'wrong approved tag/revision')
    require(re.fullmatch('[1-9][0-9]{0,18}',x.draft),'exact numeric draft ID required')
    lock=review(x.review_receipt,x.draft);base,bases=plan.base(bdir=ROOT/'plugins/connectors',trust=x.trust_root);live_proofs(lock)
    reviewed=lock['reviewed'];pins=lock['candidate_asset_pins']
    if x.phase in ('verify-unsigned','verify-signed'):verify_output(x.out,base,bases,reviewed,x.revision,x.trust_root if x.phase=='verify-signed' else None)
    elif x.phase=='prepare':require(x.images is not None,'images required');prepare(base,bases,reviewed,x.draft,x.revision,x.images,x.out,pins)
    else:require(x.images is not None,'images required');stage(base,bases,reviewed,x.draft,x.revision,x.images,x.out,x.trust_root,pins)
    print('PASS exact P019+P045 v110 draft-only '+x.phase+'; never public release or Pages')
if __name__=='__main__':main()
