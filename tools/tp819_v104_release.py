"""Explicit controlled release phases. Never sign, overwrite conflicting assets, or push Pages.
Mutating phases require maintainer-chosen exact tag token; dispatch only after review.
"""
import argparse,json,subprocess,urllib.request,urllib.parse,os,tempfile,shutil,re
from pathlib import Path
import tp819_v104_catalog as cat
REPO='ThingsPanel/thingspanel-installer'
def gh(*args):
    # No secret content read. Authorized existing GitHub CLI auth only; do not expose URLs with signed query strings.
    return subprocess.check_output(['gh',*args],text=True).strip()
def collect(l,b,images,out,revision,trust):
    cat.verify_output(l,b,out,revision,trust,signed=True);cat.verify_inputs(l,images,agents=out)
    assets={}
    for directory in (images,out):
        for p in directory.iterdir():
            cat.regular(p);cat.require(p.name not in assets,'asset name duplicate')
            assets[p.name]=(p,cat.sha(p),p.stat().st_size)
    cat.require(len(assets)==200,'must be exactly 200 release assets')
    return assets
def release(release_id,revision):
    cat.require(isinstance(release_id,str) and re.fullmatch('[1-9][0-9]{0,18}',release_id),'explicit numeric approved release ID required')
    cat.require(re.fullmatch('[0-9a-f]{40}',revision),'reviewed revision required')
    raw=json.loads(gh('api',f'repos/{REPO}/releases/{release_id}'))
    cat.require(str(raw.get('id'))==release_id and raw.get('tag_name')==cat.TAG and raw.get('target_commitish')==revision and type(raw.get('draft')) is bool,'release ID/tag/reviewed target/state mismatch')
    upload=f'https://uploads.github.com/repos/{REPO}/releases/{release_id}/assets{{?name,label}}'
    cat.require(raw.get('upload_url')==upload,'unexpected numeric asset upload endpoint')
    return {'databaseId':raw['id'],'isDraft':raw['draft'],'tagName':raw['tag_name'],'targetCommitish':raw['target_commitish'],'uploadURL':upload}
def upload_asset(info,n,p,digest,size):
    # Numeric release ID pins upload destination; gh handles auth without token extraction.
    url=info['uploadURL'].removesuffix('{?name,label}')+'?'+urllib.parse.urlencode({'name':n})
    response=json.loads(gh('api','-X','POST',url,'-H','Content-Type: application/octet-stream','--input',str(p)))
    cat.require(response.get('name')==n and response.get('digest')=='sha256:'+digest and response.get('size')==size,'uploaded asset receipt mismatch '+n)
def remote(info):
    raw=json.loads(gh('api','--paginate','--slurp',f'repos/{REPO}/releases/{info["databaseId"]}/assets?per_page=100'))
    items=[x for page in raw for x in page];cat.require(len(items)==len({x['name'] for x in items}),'duplicate remote asset names')
    return {x['name']:x for x in items}
def verify_remote(assets,info,complete=False):
    existing=remote(info);cat.require(set(existing)<=set(assets),'unexpected remote asset')
    for n,x in existing.items():
        _,digest,size=assets[n];cat.require(x.get('digest')=='sha256:'+digest and x.get('size')==size,'conflicting remote asset '+n)
    if complete:cat.require(set(existing)==set(assets),'incomplete release')
    return existing
def head_public(n):
    url=f'https://github.com/{REPO}/releases/download/{cat.TAG}/{n}'
    # Do not print or log redirect URLs; check HTTPS only.
    req=urllib.request.Request(url,method='HEAD')
    with urllib.request.urlopen(req,timeout=45) as r:cat.require(r.status==200 and r.url.startswith('https://'),'public asset unavailable '+n)
def phase(a,assets):
    if a.phase=='check':
        print('PASS 4 signed catalogs, 190 archives, 2 Agents, 200 exact assets; no remote changes');return
    cat.require(a.authorized_tag==cat.TAG,'explicit reviewed release tag required')
    cat.verify_live_baseline(cat.lock_data(),a.trust_root);cat.fetch_market(cat.lock_data())
    info=release(a.release_id,a.revision)
    if a.phase=='upload':
        cat.require(info['isDraft'],'upload only to unpublished draft')
        exist=verify_remote(assets,info)
        for n,(p,digest,size) in sorted(assets.items()):
            if n not in exist:upload_asset(info,n,p,digest,size)
        after=release(a.release_id,a.revision);cat.require(after['isDraft'],'release changed state during draft staging');verify_remote(assets,after,True);print('PASS full draft only, no publish/Pages activation')
    elif a.phase=='publish':
        verify_remote(assets,info,True)
        if info['isDraft']:gh('api','-X','PATCH',f'repos/{REPO}/releases/{a.release_id}','-F','draft=false','-f','make_latest=false')
        after=release(a.release_id,a.revision);cat.require(not after['isDraft'],'release still draft');verify_remote(assets,after,True)
        print('Qualified release public; original live Pages unchanged')
    elif a.phase=='activate-stage':
        cat.require(not info['isDraft'],'publish exact complete release first');verify_remote(assets,info,True)
        cat.require(a.activation_stage and not a.activation_stage.exists(),'fresh independent activation stage required')
        # Must be an independently captured, approved stock signed-release smoke artifact.
        cat.require(a.smoke and a.smoke_sha256 and cat.sha(a.smoke)==a.smoke_sha256,'reviewed exact signed P001 smoke artifact required')
        cat.require(a.smoke_run and re.fullmatch(r'[0-9]+',a.smoke_run),'authenticated official smoke run ID required')
        run=json.loads(gh('run','view',a.smoke_run,'--repo',REPO,'--json','status,conclusion,headSha,workflowName,attempt,event'))
        cat.require(run['status']=='completed' and run['conclusion']=='success' and run['headSha']==a.revision and run['workflowName']=='TP819 P001 official signed release / Pages stock smoke (read-only)' and run['event']=='workflow_dispatch','official smoke run source/status mismatch')
        meta=json.loads(gh('api',f'repos/{REPO}/actions/runs/{a.smoke_run}'))
        workflow=json.loads(gh('api',f'repos/{REPO}/actions/workflows/tp819-v104-p001-official-smoke.yml'))
        cat.require(meta['path']=='.github/workflows/tp819-v104-p001-official-smoke.yml' and meta['workflow_id']==workflow['id'] and meta['head_branch']=='main' and meta['head_sha']==a.revision and meta['run_attempt']==run['attempt'] and meta['event']=='workflow_dispatch' and meta['status']=='completed' and meta['conclusion']=='success','official smoke workflow path/main/attempt mismatch')
        artifact=f'P001-official-signed-release-{a.smoke_run}-{run["attempt"]}'
        with tempfile.TemporaryDirectory(prefix='tp819-official-smoke-proof-') as d:
            gh('run','download',a.smoke_run,'--repo',REPO,'--name',artifact,'--dir',d)
            actual=Path(d)/'acceptance.txt';cat.regular(actual)
            cat.require(cat.sha(actual)==a.smoke_sha256,'authenticated release-mode smoke artifact SHA mismatch')
        smoke=a.smoke.read_text()
        p001=cat.lock_data()['candidates'][0];cat.require(p001['id']=='http-poll','P001 lock order')
        cat.require('PASS OFFICIAL SIGNED P001 RELEASE INSTALL' in smoke and cat.TAG in smoke and p001['images']['amd64']['image_id'] in smoke and p001['images']['amd64']['image_archive_sha256'] in smoke and 'PASS exact-clean-image-absent' in smoke and 'PASS actual stock Agent catalog API preserves http-adapter 1.2.1 alongside http-poll 1.0.1' in smoke and 'PASS exact-release-archive-byte-check' in smoke and 'FAIL' not in smoke,'P001 official signed smoke incomplete')
        for profile in ('T001','T007'):
            for gate in ('bound device discovery','exact current values through tenant API','exact history data through tenant API','online through tenant API','unbound device discovery'):
                cat.require(f'PASS {profile} {gate}' in smoke,'fixture gate missing')
        for n in assets:head_public(n)
        parent=a.activation_stage.resolve().parent;tmp=Path(tempfile.mkdtemp(prefix='tp819-pages-stage-',dir=parent))
        try:
            for arch in cat.ARCHES:
                for store in cat.STORES:
                    f=cat.variant(arch,store)
                    for n in (f,f+'.sig'):
                        src,digest,size=assets[n];dst=tmp/n;shutil.copyfile(src,dst);cat.require(cat.sha(dst)==digest and dst.stat().st_size==size,'activation-stage copy mismatch')
            cat.require(len(list(tmp.iterdir()))==8,'activation-stage count')
            os.rename(tmp,a.activation_stage) # only local independent directory, not live Pages
        except BaseException:
            shutil.rmtree(tmp,ignore_errors=True);raise
        print('Eight verified files in independent stage only. Review/commit/push to activate Pages separately.')
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('phase',choices=['check','upload','publish','activate-stage']);p.add_argument('--images',type=Path,required=True);p.add_argument('--signed',type=Path,required=True);p.add_argument('--trust-root',type=Path,required=True);p.add_argument('--revision',required=True);p.add_argument('--authorized-tag');p.add_argument('--release-id',help='exact approved numeric release ID for all mutating phases');p.add_argument('--activation-stage',type=Path);p.add_argument('--smoke',type=Path);p.add_argument('--smoke-sha256');p.add_argument('--smoke-run');a=p.parse_args()
    l=cat.lock_data();b=cat.baselines(l,a.trust_root);assets=collect(l,b,a.images,a.signed,a.revision,a.trust_root);phase(a,assets)
if __name__=='__main__':main()
