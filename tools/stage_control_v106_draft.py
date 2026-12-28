"""Exact three-control draft preparation/staging; no release creation or publication."""
import argparse
import hashlib
from pathlib import Path
import re
import time

import plan_control_v106_catalog as plan
import replace_modbus_v103_catalog as prior
import stage_modbus_v103_draft as staging
import tp819_v104_catalog as v104
from build_connector_catalog import image_metadata, require
import plugin_catalog

LOCK=prior.ROOT/'packaging/control-v106-draft-lock.json'
TAG=plan.PROPOSED_TAG
CANDIDATE_PIN='c064fff0df031970b0d55f88e6f2699b6a062acc55c2d16e8656e534d1d8c2e5'
RUNS={
    'shelly-local': ((52278234631,'build-license-candidate.yml'),(52278910093,'acceptance-v1410.yml')),
    'sonoff-local': ((52278461865,'build-candidate.yml'),(52278461865,'build-candidate.yml')),
    'fritz-aha-local': ((52279215225,'build-license-candidate.yml'),(52279964736,'acceptance-v1410.yml')),
}
FINAL_FRITZ_RUN=52282281234
FINAL_FRITZ_HEAD='90d5509507b29f74597007b31f98837754e0c1aa'


def load_review(path=LOCK):
    lock=plan.strict_json(path)
    require(lock['schema']=='tp819-control-v106-draft-lock-v1' and
            lock['release_tag']==TAG and lock['catalog_version']==plan.PROPOSED_VERSION and
            lock['base_inventory_sha256']==plan.BASE_PIN and set(lock['reviewed'])==set(plan.SCOPE),
            'wrong draft lock scope')
    require(hashlib.sha256(plan.jbytes(lock['reviewed'])).hexdigest()==CANDIDATE_PIN, 'exact three candidate receipt metadata changed')
    for name,r in lock['reviewed'].items():
        h,m=r['handoff'],r['manifest']
        require(prior.hex64(r['handoff_sha256']) and prior.hex64(r['manifest_sha256']) and
                h['id']==m['plugin_id']==name and h['repository']=='ThingsPanel/thingspanel-connector-'+name and
                prior.hex40(h['source_commit']) and h['version']==m['version']=='1.0.2' and
                h['public_index']==m['image'] and prior.image_id(h['public_index'].rsplit('@',1)[-1]) and
                m['repository_url']=='https://github.com/'+h['repository'] and
                m['documentation_url']==m['repository_url']+'/blob/'+h['source_commit']+'/README.md' and
                m['license']=='Apache-2.0' and set(m['architectures'])==set(prior.ARCHES) and
                set(h['images'])==set(prior.ARCHES) and
                plan.proof_record(h['build_evidence']) and plan.proof_record(h['stock_acceptance_evidence']),
                'missing reviewed candidate metadata: '+name)
        for receipt,(run,_) in zip((h['build_evidence'],h['stock_acceptance_evidence']),RUNS[name]):
            require(receipt['run']==run and receipt['attempt']==1,'wrong source/packaged proof: '+name)
    receipt = lock['root_review_receipt_sha256']
    if receipt is not None:
        receipt_path = path.with_name('control-v106-root-review.json')
        prior.regular(receipt_path)
        require(prior.hex64(receipt) and prior.digest(receipt_path)==receipt,
                'independent maintainer review receipt bytes changed')
    return lock


def authorize(lock, approval):
    require(prior.hex64(approval) and lock['root_review_receipt_sha256']==approval,
            'HOLD: independent maintainer review receipt required')
    p=lock['fritz_final_proof']
    h=lock['reviewed']['fritz-aha-local']['handoff']
    require(isinstance(p,dict) and set(p)=={'run','attempt','head_sha','source_commit','public_index','receipt_sha256','runtime_contract_sha256','artifact_id','artifact_sha256'} and
            p['run']==FINAL_FRITZ_RUN and p['attempt']==1 and p['head_sha']==FINAL_FRITZ_HEAD and
            p['source_commit']==h['source_commit'] and p['public_index']==h['public_index'] and
            p['receipt_sha256']=='970d79fba5ea44d49cd05b086beb90637ae4a96d78a9bb4af7e3acfa3168756d' and
            p['artifact_id']==18043599947 and p['artifact_sha256']=='16396acfca02579997f90a7b6ae093afd69eeafef215dc6c412f78ca5011f5aa' and
            p['runtime_contract_sha256']==hashlib.sha256(plan.jbytes(h['template'])).hexdigest(),
            'HOLD: exact successful FRITZ production-parameter stock receipt required')


def verify_run(repo,run,head,workflow,attempt):
    info=staging.gh_json(f'repos/{repo}/actions/runs/{run}')
    require(info.get('id')==run and info.get('head_sha')==head and
            info.get('path')=='.github/workflows/'+workflow and
            info.get('run_attempt')==attempt and info.get('status')=='completed' and
            info.get('conclusion')=='success',
            'required immutable source/packaged proof did not pass: '+str(run))


def live_proofs(lock):
    for name,r in lock['reviewed'].items():
        h=r['handoff']
        for receipt,(run,path) in zip((h['build_evidence'],h['stock_acceptance_evidence']),RUNS[name]):
            verify_run(h['repository'],run,h['source_commit'],path,receipt['attempt'])
    verify_run(lock['reviewed']['fritz-aha-local']['handoff']['repository'],
               FINAL_FRITZ_RUN,FINAL_FRITZ_HEAD,'acceptance-v1410.yml',1)
    p=lock['fritz_final_proof']
    require(isinstance(p,dict),'missing final proof')
    artifact=staging.gh_json('repos/ThingsPanel/thingspanel-connector-fritz-aha-local/actions/artifacts/'+str(p['artifact_id']))
    require(artifact.get('id')==p['artifact_id'] and artifact.get('expired') is False and
            artifact.get('digest')=='sha256:'+p['artifact_sha256'] and
            artifact.get('workflow_run',{}).get('id')==FINAL_FRITZ_RUN and
            artifact.get('workflow_run',{}).get('head_sha')==FINAL_FRITZ_HEAD,
            'final FRITZ proof artifact missing or changed')


def assets(reviewed):
    return {p['release_asset']:{'sha256':p['image_archive_sha256'],'size':p['image_archive_size']}
            for r in reviewed.values() for p in r['handoff']['images'].values()}


def verify_inputs(base,reviewed,images):
    plan.verify_image_inventory(base,reviewed,images)
    for name,r in reviewed.items():
        h=r['handoff']
        for arch,img in h['images'].items():
            path=images/img['release_asset']
            meta=image_metadata(path,arch,name,repo_tag=img['repo_tag'])
            require(all(meta[k]==img[k] for k in meta),'changed exact candidate image metadata')
            v104.verify_candidate_archive(h,arch,path)
            require(plan.app_digest(path)==img['app_sha256'],'changed candidate executable')


def verify_output(out,base,bases,reviewed,revision,trust=None):
    prior.directory(out)
    names={prior.catalog_name(a,s) for a in prior.ARCHES for s in prior.STORES}
    if trust is not None:names|={n+'.sig' for n in names}
    require({p.name for p in out.iterdir()}==names,'wrong catalog output inventory')
    first=out/prior.catalog_name(prior.ARCHES[0],prior.STORES[0])
    now=plan.strict_json(first)['published_at']
    expected=plan.plan_catalogs(base,bases,reviewed,revision,now)
    for (a,s),cat in expected.items():
        path=out/prior.catalog_name(a,s);prior.regular(path)
        require(path.read_bytes()==prior.render(cat),'unsigned catalog bytes differ')
        if trust is not None:
            prior.regular(Path(str(path)+'.sig'))
            require(plugin_catalog.load_verified(path,trust)==cat,'signed catalog differs')


def draft_scope(draft,revision):
    require(re.fullmatch('[1-9][0-9]{0,18}',draft or '') and prior.hex40(revision),
            'exact numeric draft ID and reviewed main SHA required')
    # Do not touch another release, even the existing held Modbus draft.
    releases=staging.gh_json('--paginate','--slurp',f'repos/{staging.REPO}/releases?per_page=100')
    matching=[x for page in releases for x in page if x['tag_name']==TAG]
    require(len(matching)==1 and str(matching[0]['id'])==draft,'duplicate/missing candidate draft')
    return staging.release(draft,TAG,revision,True)


def prepare(base,bases,reviewed,draft,revision,images,out):
    old=staging.previous(base)
    draft_scope(draft,revision)
    candidates=assets(reviewed)
    require(len(candidates)==6,'six exact candidate archives required')
    new=staging.matches(staging.asset_inventory(draft),candidates,True)
    prior.safe_output(images);prior.safe_output(out,images)
    images.mkdir()
    for n,p in sorted(base['previous_assets'].items()):
        if n in candidates:
            staging.download(new[n],images/n,candidates[n])
        elif n.endswith('.tar') or n.startswith('tp-agent-linux-'):
            staging.download(old[n],images/n,p)
    verify_inputs(base,reviewed,images)
    prior.write_unsigned(out,plan.plan_catalogs(base,bases,reviewed,revision,int(time.time())),images)
    verify_output(out,base,bases,reviewed,revision)
    draft_scope(draft,revision)
    staging.matches(staging.asset_inventory(draft), candidates, True)


def stage(base,bases,reviewed,draft,revision,images,out,trust):
    staging.previous(base)
    draft_scope(draft,revision)
    verify_inputs(base,reviewed,images)
    verify_output(out,base,bases,reviewed,revision,trust)
    final={}
    for directory in (images,out):
        for p in directory.iterdir():
            prior.regular(p)
            require(p.name not in final,'duplicate local asset')
            final[p.name]={'path':p,'size':p.stat().st_size,'sha256':prior.digest(p)}
    require(set(final)==set(base['previous_assets']) and len(final)==200,'wrong final exact inventory')
    current=staging.matches(staging.asset_inventory(draft),final,False)
    require(set(assets(reviewed))<=set(current),'initial six reviewed archives absent')
    from urllib.parse import urlencode
    for n,pin in sorted(final.items()):
        if n in current:continue
        endpoint=draft_scope(draft,revision)
        uploaded=staging.gh_json('-X','POST',endpoint+'?'+urlencode({'name':n}),
                                  '-H','Content-Type: application/octet-stream','--input',str(pin['path']))
        require(uploaded.get('name')==n,'uploaded name mismatch')
        staging.matches({n:uploaded},{n:pin},True)
    draft_scope(draft,revision)
    staging.matches(staging.asset_inventory(draft),final,True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('phase',choices=('prepare','verify-unsigned','verify-signed','stage'))
    for k in ('revision','approved-revision','authorized-tag','draft','review-receipt'):
        p.add_argument('--'+k,required=True)
    p.add_argument('--images',type=Path)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--trust-root',required=True,type=Path)
    a=p.parse_args()
    require(a.authorized_tag==TAG and a.revision==a.approved_revision and prior.hex40(a.revision),'wrong approved tag or main SHA')
    lock=load_review();authorize(lock,a.review_receipt)
    base,bases=plan.base_plan(a.trust_root)
    reviewed=lock['reviewed']
    live_proofs(lock)
    require(re.fullmatch('[1-9][0-9]{0,18}',a.draft),'exact numeric draft ID required')
    if a.phase in ('verify-unsigned','verify-signed'):
        verify_output(a.out,base,bases,reviewed,a.revision,a.trust_root if a.phase=='verify-signed' else None)
    else:
        require(a.images is not None,'exact image directory required')
        if a.phase=='prepare':prepare(base,bases,reviewed,a.draft,a.revision,a.images,a.out)
        else:stage(base,bases,reviewed,a.draft,a.revision,a.images,a.out,a.trust_root)
    print('PASS exact draft-only '+a.phase+'; not a published release')

if __name__=='__main__':main()
