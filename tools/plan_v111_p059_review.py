"""Local-only, exact P059 v111 plan against genuine signed v110 candidate and actual public release receipt.

No release/draft identity for v111, publication, upload, download, signing, or
remote API. The preview uses the actual current official installer revision for
comparison only, not an approved final installer revision. Actual v110 public release, DEFAULT Pages and both preceding raw signed stock gates independently verified. Future v111 root release/draft/signing review remains HOLD.
"""
import argparse,copy,hashlib,json,subprocess,time
from pathlib import Path
import replace_modbus_v103_catalog as prior
import plan_control_v106_catalog as shared
from build_connector_catalog import ARCHES,digest,image_metadata,require
import plugin_catalog,plugin_bundle,tp819_v104_catalog as v104
HERE=Path(__file__).resolve().parents[1]
ID='tinkerforge-warp-ws-local'
CIDR='WARP_ALLOWED_CIDRS'
NEW_TAG='plugin-connectors-v1.0.11' # proposed only
NEW_VERSION='1.6.7' # proposed only
PREVIOUS_TAG='plugin-connectors-v1.0.10'
PREVIOUS_VERSION='1.6.6'
V110_RELEASE_TARGET='a31cc9c214397724107023481584d01021979428'
PREVIEW_REVISION='51332a4f3696f9e6e256ef18a0295ef2f57408e3'
PREVIEW_TREE='056f4f97bef697bd878360aaa0ca7406e10c26d2'
PAGES_RECEIPT='b7f812f89f5f74354437e366bca57b04b8965a453e6e50b3e0d8d1b579f02694'
OLD_SOURCE='5023f87ad6f2ab7bb619d2f0307083114b52b65e'
SOURCE='18c2d192e26cdb070e47ba1cd362d2953326ecac'
SOURCE_TREE='47a62e8506abacf8265be2a031ac7824f884224a'
MERGE='9e9eaff4b6b32f256318fe3e5201030cfa66535f'
MERGE_HEAD='f55e757df64cf74f8017de36232f84b75f261657'
MERGE_BASE='38758aa89739c26b0c341fcfa7c8e36a592cc8fd'
MERGE_TREE='825c739c3cc96ff167e576172dde15ffa6dfb58b'
IMAGE='ghcr.io/thingspanel/thingspanel-connector-'+ID+'@sha256:d485f4f3e3083241f0a9d2382ee112cc34be171270e9fd07e1f38ad76bf11de3'
PRIVATE_RECEIPT='531e2282a389e53635c0e3a668f61ae6ce71891cc7ad664a52bf747ac71c9e0f'
PUBLIC_RECEIPT='34d1e271548227e0a0566d18ad526c980c8cada770fce9c4867cc61f021e96dc'
PUBLIC_METADATA='dd02715e4375987824123e68f5e993d8eed6a7dd54969263474da3658226f452'
INVENTORY_SEMANTIC='8bedc6b99a8e25f7226cace227045840600432c28b82a778e56160438bc01a6c'
PUBLIC_ASSETS_SEMANTIC='339ea8e2c1ba14cacaa81fc7770b8daeb5b08842641a2cb4061fb698475b1c38'
MANIFEST_SEMANTIC='b82cccca894c7540d72ca1d8ea5529350ba5357e17d4cc44bd1b629ed3f76621'
SOURCE_TEMPLATE_SHA='c6e61dd3a824c12391ffab46c222c7b0c3d4e661b64075d10cfd8a1683b1791c'
REVIEW_TEMPLATE_SHA='41ee8546655a310350fc99750e20aeb997dce02808dc2c0291cb0b611f2a7aa8'
REVIEW_TEMPLATE_CANONICAL_SHA='8977b6728266211a9caf695339d5972cec91018171af13515f10eaa53093130a'
CANDIDATE_SEMANTIC='ea3882ec368a950426f7b9ca392a6eb62c76405f853ba0c9335e56f64916e4cd'
BASELINE_PREVIOUS='5a4e22ef40c32d4cb521faae6e04c2267a9ea49f76ee67b1cfd16d58cdd5175d'
# Exact private signer output bytes and canonical semantic hashes, never public pins.
SIGNED={
 ('amd64','classic'):('0f572a12fcdab9aa5f83c84dab191ef8d9d92dd2eb761672ec65b2b936d97521','7e4bdb2d91868c7acbf8bcb07ccc8c36ccbea8e56bb1d100005fcee57667ec36','334e0c103c25ec7afe005691d208442d96ec790d8481de0fd81fd07361f3c77f'),
 ('amd64','containerd'):('44cf6ef25ef351f3b80ce195748db064df105a9b64adbec485e8fb6c78fa912a','999697af1f7b10d349e9e7fb77eee1df9f811cbeefc080067da79ad11f6a94b3','9cbe59c0b36eae86f0d341df9aaec4981e10b9dd49ea5038c587c9ac326defa1'),
 ('arm64','classic'):('7ffe13e22d95c3d3096138acfc899e3f3c85014e30c115c27688a117a9b94393','812ba0c536f8dccfd8a907afd8098bc9d1ab13981c473fd767ea243c7c7d522e','2847d13e3ba2d4c6f746ac8a34c441ae8df0b4585eea54f1b578ca31c136e951'),
 ('arm64','containerd'):('c2e96da7a6e2d1fbff52d5f364506732e697fbd2146b7cc9bf8569bf20991940','aec8db889f65f8f3d3c841b902e10f9dd3d352bdf85f289eeca67fc52f1576ae','d116b45830b56bf91aa69b4ea8bfbc3f5def4493ec6e6c00f4d8ded510cd8696')
}
PROOFS={
 'candidate-archive-handoff.json':'3069d6a46aee7defccd9e8ec7fd5c8713bed3042f5b565aebf2ba1ab6aeb3b22',
 'postmerge-source-evidence.json':'41bf2167cb3f60af9403b9c53f9399c10a5a478212606b506632f4d587ab4772',
 'source-stock-acceptance.txt':'e12ddbbc332bfa26a768ef26c1c67fd04fb1d1d793ecc0fd712eda604bb5383d',
 'package-candidate-receipt.json':'ca702504207fbf70ccd2e3409d758657647bc2710087adbe47722e2bb0273feb',
 'packaged-stock-acceptance.txt':'bd78c011013df01831b427ae20027b2d273cc3a4dff4342e656b30199a24b6c2',
 'stock-archive-evidence.json':'ad77203c6b157adb177dcac3d2dcdf6580092bf2440383708e0a8a5cf1d47619',
 'manifest.ready-for-root-review.json':'ebf6d1c923ec62e298e21581d0c72852fe518d4b455c3e226a167f5a16ea0cfe',
 'signed-baseline-entry-evidence.json':'6d813192956f09b8f8e7d445e2332c646aa40f3478062c90c1fe9772a9b0ced0',
}
# Package source was merged through a later CI-only exact head (not equal tree).
# Do not allow generic ci/** or README/production wildcards.
SOURCE_DIFF={
 ('M','.github/workflows/build-candidate.yml'),
 ('M','ci/package/test_verify_candidate.py'),
 ('M','ci/package/verify_candidate.py'),
 ('M','ci/package/verify_notices.sh'),
 ('M','ci/v1410/README.md'),
 ('M','ci/v1410/catalog-entry.json'),
 ('M','ci/v1410/control_after_unbind.py'),
 ('M','ci/v1410/control_sdk_readiness.py'),
 ('M','ci/v1410/lab_install_p059.py'),
 ('A','ci/v1410/package_stock_identity.py'),
 ('A','ci/v1410/packaged-candidate-receipt.json'),
 ('M','ci/v1410/run.sh'),
 ('A','ci/v1410/test_package_stock_identity.py'),
 ('M','ci/v1410/verify_running_policy.py')
}
def canonical(x):
    return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def pinned(p,sha):
    prior.regular(p);require(digest(p)==sha,'exact reviewed input pin mismatch: '+p.name);return p
def git(repo,*a):
    return subprocess.check_output(['git','-C',str(repo),*a],stderr=subprocess.DEVNULL,timeout=15).decode().strip()
def verify_source(repo,merge):
    require(merge['merge_commit']==MERGE and merge['tree']==MERGE_TREE and merge['parents']==[MERGE_BASE,MERGE_HEAD] and merge['exact_package_source']==SOURCE and merge['main_readback']==MERGE and merge['package_source_ancestor'] is True and merge['tree_equals_reviewed_head'] is True,'wrong source merge receipt')
    require(git(repo,'rev-parse',SOURCE+'^{tree}')==SOURCE_TREE and git(repo,'rev-parse',MERGE+'^{tree}')==MERGE_TREE and git(repo,'rev-parse',MERGE_HEAD+'^{tree}')==MERGE_TREE,'wrong source/head/merge tree')
    require(git(repo,'show','-s','--format=%P',MERGE).split()==[MERGE_BASE,MERGE_HEAD],'wrong merge parents')
    require(subprocess.run(['git','-C',str(repo),'merge-base','--is-ancestor',SOURCE,MERGE],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0,'package source not ancestor of merge')
    d={tuple(x.split('\t')) for x in git(repo,'diff','--name-status','--no-renames',SOURCE,MERGE).splitlines()}
    require(d==SOURCE_DIFF,'source vs merge differs outside exact 14 CI files')
    require(not git(repo,'diff','--name-only',SOURCE,MERGE,'--','*.go','go.mod','go.sum','Dockerfile','.dockerignore'),'runtime source drift')
    # Package build excludes CI and workflow directory; unchanged .dockerignore
    # is required as well, so approved CI diffs cannot affect Docker context.
    exclusion=git(repo,'show',SOURCE+':.dockerignore').splitlines()
    require('ci' in exclusion and '.github' in exclusion,'runtime build exclusions missing')
    return {'package_tree':SOURCE_TREE,'merge_tree':MERGE_TREE,'merge_parents':[MERGE_BASE,MERGE_HEAD],'exact_ci_diff':sorted(SOURCE_DIFF)}
def verify_template_provenance(source_raw,review_template_raw,h):
    require(hashlib.sha256(source_raw).hexdigest()==SOURCE_TEMPLATE_SHA==h['source_template_sha256'],'source raw template pin drift')
    require(hashlib.sha256(review_template_raw).hexdigest()==REVIEW_TEMPLATE_SHA==h['template_sha256'],'review raw template pin drift')
    source=json.loads(source_raw);review=json.loads(review_template_raw)
    require(source==h['source_template'] and review==h['template'],'template JSON/evidence drift')
    require(hashlib.sha256(shared.jbytes(review)).hexdigest()==REVIEW_TEMPLATE_CANONICAL_SHA,'review canonical template pin drift')
    derived=copy.deepcopy(source)
    require('delivery' not in derived and 'display_name' not in derived and 'source_commit' not in derived and derived['image_id']=='sha256:'+'0'*64,'unexpected source template prior derivation')
    derived.update(delivery='on-demand',image_id=h['images']['arm64']['image_id'],source_commit=SOURCE,display_name=review['display_name'],description=review['description'])
    derived['platform']['service_plugin']['name']=review['display_name']
    derived['platform']['service_plugin']['description']=review['description']
    require(derived==review,'template derivation changes beyond exact reviewed delivery, ARM64 ID/source, display text')
    return review
def runtime_contract(old,t):
    require(old['id']==t['id']==ID and old['kind']==t['kind']=='service' and old['version']=='1.0.1' and old['source_commit']==OLD_SOURCE and t['version']=='1.0.2','wrong P059 predecessor or target')
    for k in ('args','delivery','entrypoint','env','env_user','health','identity'):
        require(t[k]==old[k],'production contract changed: '+k)
    require(t['delivery']=='on-demand' and t['entrypoint']=='/app' and t['args']==[] and t['env'][-1]=='SERVICE_SYNC_INTERVAL=10s','runtime defaults changed')
    require(set(t['env_user'])=={CIDR},'new env forbidden')
    c=t['env_user'][CIDR];require(c['required'] is True and c['secret'] is False and 'default' not in c and '/0 forbidden' in c['description'],'operator CIDR contract weakened')
    p,o=t['platform'],old['platform']
    require(set(p)==set(o) and all(p[k]==o[k] for k in ('binding','http_port','network_alias','service_identifier')) and p['binding']=='none','platform identity changed')
    require(p['service_plugin']['service_type']==o['service_plugin']['service_type']==2 and p['service_plugin']['config']==o['service_plugin']['config'],'plugin scope changed')
    require(t['display_name']==p['service_plugin']['name']=='WARP 本地充电桩：监测与授权停止 [tinkerforge-warp-ws-local]' and t['description']==p['service_plugin']['description'] and 'stop only' in t['description'],'descriptive scope mismatch')
def load_review_baseline(inputs):
    r=shared.strict_json(pinned(inputs/'v110-private-signed-root-receipt.json',PRIVATE_RECEIPT))
    require(r['scope']=='independent post-sign private draft only; no publish/Pages/market' and r['draft'] is True and r['public_v110_ref_absent'] is True and r['all_jobs_success'] is True and r['run']==52357291105 and r['attempt']==2 and r['head_sha']==V110_RELEASE_TARGET and r['assets']==200 and r['retained_archives']==186 and r['retained_agents']==2 and r['prior_v109_all200_unchanged'] is True,'wrong private signer receipt')
    # Later authentic public promotion and independent default Pages receipts:
    # exact same private signed bytes and 200 actual public assets. Raw stock gates still HOLD.
    pub=shared.strict_json(pinned(inputs/'root-independent-public-promotion.json',PUBLIC_RECEIPT))
    release=shared.strict_json(pinned(inputs/'v110-public-release.json',PUBLIC_METADATA))
    require(pub['id']==release['id']==501276932 and pub['tag']==release['tag_name']==PREVIOUS_TAG and pub['target']==release['target_commitish']==V110_RELEASE_TARGET and release['draft'] is False and pub['published_at']==release['published_at'] and pub['public_release_all200_same_private'] is True and pub['public_tag_verified'] is True and pub['root_private_receipt_sha256']==PRIVATE_RECEIPT,'wrong actual v110 public receipt')
    pages=shared.strict_json(pinned(inputs/'root-independent-v110-pages-gate.json',PAGES_RECEIPT))
    require(pages['pages_commit']==PREVIEW_REVISION and pages['tree']==PREVIEW_TREE and pages['public_release_id']==release['id'] and pages['pages_run']==52362522367 and pages['deployment_conclusion']=='success' and pages['signed_release']==PREVIOUS_TAG and pages['catalog_version']==PREVIOUS_VERSION and pages['entries']==95 and pages['untouched']==93 and pages['stock_root_signatures_verified'] is True and pages['targets']=={'P019':'1.0.2','P045':'1.0.4'} and pages['scope']=='actual default Pages gate, no stock or market yet','wrong actual v110 activation receipt')
    actual={}
    for a in release['assets']:
        n=a['name'];require(n not in actual and a['state']=='uploaded' and type(a['id']) is int and a['id']>0 and type(a['size']) is int and a['size']>0 and prior.image_id(a['digest']),'invalid actual public asset')
        actual[n]={'asset_id':a['id'],'sha256':a['digest'].removeprefix('sha256:'),'size':a['size']}
    require(len(actual)==200 and len({x['asset_id'] for x in actual.values()})==200,'wrong actual public asset inventory')
    trust=pinned(inputs/'stock-public.pem',prior.TRUST)
    prev=shared.strict_json(pinned(HERE/'packaging/v110-batch-baseline-lock.json',BASELINE_PREVIOUS))
    predecessor=shared.strict_json(pinned(inputs/'signed-baseline-entry-evidence.json',PROOFS['signed-baseline-entry-evidence.json']))
    p=inputs/'v110-private-signed';prior.directory(p)
    names={prior.catalog_name(a,s)+x for a in ARCHES for s in prior.STORES for x in ('','.sig')}
    require({f.name for f in p.iterdir()}==names,'expected exact 8 private signed files')
    live=inputs/'actual-v110-default-pages';prior.directory(live)
    require({f.name for f in live.iterdir()}==names==set(pages['exact_live_files']),'wrong exact actual default Pages file set')
    for a,s in SIGNED:
        n=prior.catalog_name(a,s)
        for i,k in enumerate((n,n+'.sig')):
            require(pub['public_eight_bytes_same_signed'][k]==SIGNED[a,s][i]==actual[k]['sha256'] and (p/k).stat().st_size==actual[k]['size'],'actual public signed catalog metadata mismatch')
            prior.verify_asset(live/k,pages['exact_live_files'][k]);require((live/k).read_bytes()==(p/k).read_bytes(),'actual DEFAULT Pages bytes differ from signed/public receipt')
        require(plugin_catalog.load_verified(p/n,trust)==plugin_catalog.load_verified(live/n,trust),'private/public semantic mismatch')
    b,inventory=load_exact_catalogs(live,trust,actual)
    for (a,s),c in b.items():
        n=prior.catalog_name(a,s);agent='tp-agent-linux-'+a
        pin=prev['previous_assets'][agent]
        require(actual[agent]['sha256']==pin['sha256'] and actual[agent]['size']==pin['size'],'actual retained Agent metadata mismatch')
        require(next(e for e in c['plugins'] if e['id']==ID)==predecessor[n]['entry'],'P059 predecessor entry drift since signed v109')
    return b,inventory
def load_exact_catalogs(bdir,trust,actual):
    """Historical signed/default fixture or actual activated directory: exact four raw/eight files and public 200-asset metadata only."""
    require(canonical(actual)==PUBLIC_ASSETS_SEMANTIC and len(actual)==200 and len({v['asset_id'] for v in actual.values()})==200,'wrong exact public all200 metadata')
    prior.regular(trust);require(digest(trust)==prior.TRUST,'wrong stock trust root')
    prior.directory(bdir)
    names={prior.catalog_name(a,s)+suffix for a in ARCHES for s in prior.STORES for suffix in ('','.sig')}
    require({f.name for f in bdir.iterdir()}==names,'wrong exact eight catalog files')
    b={};order=None;validity=None;inventory={};assets=set()
    for a in ARCHES:
        common=None
        for s in prior.STORES:
            n=prior.catalog_name(a,s);f=pinned(bdir/n,SIGNED[a,s][0]);pinned(bdir/(n+'.sig'),SIGNED[a,s][1])
            for i,k in enumerate((n,n+'.sig')):
                require(SIGNED[a,s][i]==actual[k]['sha256'] and (bdir/k).stat().st_size==actual[k]['size'],'actual public signed catalog metadata mismatch')
            c=plugin_catalog.load_verified(f,trust);require(canonical(c)==SIGNED[a,s][2],'actual DEFAULT Pages semantic/signature drift');b[a,s]=c
            require(c['release_tag']==PREVIOUS_TAG and c['version']==PREVIOUS_VERSION and c['target_platform']=='linux/'+a and c.get('image_store','classic')==s,'wrong exact predecessor')
            ids=[x['id'] for x in c['plugins']];require(order is None or ids==order,'entry order changed');order=ids
            require(len(ids)==len(set(ids))==95 and ids.count(ID)==1,'wrong 95 entry set')
            window=c['published_at'],c['expires_at'];require(validity is None or window==validity,'publication window drift');validity=window
            agent='tp-agent-linux-'+a;pin=actual[agent];require(c['agent_sha256']==pin['sha256'],'retained Agent digest mismatch')
            inventory[agent]=pin;assets.update((n,n+'.sig',agent))
            identities=[]
            for e in c['plugins']:
                plugin_catalog.check_entry(e);an=plugin_bundle._release_image_name(e['id'],a);assets.add(an)
                pin=actual[an]
                require(prior.image_id(e['image_id']) and e['image_archive_sha256']==pin['sha256'] and e.get('image_archive_size',pin['size'])==pin['size'],'actual image/archive pin mismatch')
                require(an not in inventory or inventory[an]==pin,'classic/containerd archive mismatch');inventory[an]=pin
                if e['id']==ID:require(e['source_commit']==OLD_SOURCE and e['version']=='1.0.1','P059 predecessor changed during v110')
                identities.append({k:v for k,v in e.items() if k!='image_id'})
            require(common is None or common==identities,'classic/containerd differ beyond image IDs');common=identities
            require(next(x for x in c['plugins'] if x['id']=='homematic-local')['version']=='1.0.2' and next(x for x in c['plugins'] if x['id']=='shelly-local')['version']=='1.0.4','v110 target updates missing')
            plugin_catalog.validate_catalog_bundle(c)
    require(len(inventory)==192 and len(assets)==200 and assets==set(actual) and sum(n.endswith('.tar') for n in inventory)==190,'wrong exact candidate baseline inventory')
    require(canonical(inventory)==INVENTORY_SEMANTIC,'actual v110 192 inventory semantic drift')
    return b,inventory
def target(inputs,source_repo,archives):
    for n,sha in PROOFS.items():pinned(inputs/n,sha)
    h=shared.strict_json(inputs/'candidate-archive-handoff.json');m=shared.strict_json(inputs/'manifest.ready-for-root-review.json');merge=shared.strict_json(inputs/'postmerge-source-evidence.json')
    require(h['schema']=='tp819-candidate-archive-handoff-v1' and h['task']=='P059' and h['id']==m['plugin_id']==ID and h['version']==m['version']=='1.0.2' and h['repository']=='ThingsPanel/thingspanel-connector-'+ID and h['source_commit']==SOURCE and h['source_tree']==SOURCE_TREE and h['source_pr_head']==MERGE_HEAD and h['public_index']==m['image']==IMAGE and m['license']=='Apache-2.0','candidate identity or fee policy drift')
    require(h['fee_policy'].startswith('FREE Apache-2.0') and m['documentation_url']=='https://github.com/'+h['repository']+'/blob/'+SOURCE+'/README.md','candidate policy or immutable documentation drift')
    require(merge['archive_handoff_sha256']==PROOFS['candidate-archive-handoff.json'] and merge['docs_url']==m['documentation_url'],'source merged docs / archive receipt drift')
    verify_source(source_repo,merge)
    require(set(h['images'])==set(ARCHES),'exact two immutable archives')
    pkg=shared.strict_json(inputs/'package-candidate-receipt.json')
    require(pkg['source']==SOURCE and pkg['index_digest']==IMAGE.split('@')[1] and pkg['run']=='52351640059','package source/OCI proof mismatch')
    require(h['build_evidence']['sha256']==PROOFS['package-candidate-receipt.json'] and h['source_acceptance_evidence']['sha256']==PROOFS['source-stock-acceptance.txt'] and h['stock_acceptance_evidence']['sha256']==PROOFS['packaged-stock-acceptance.txt'],'source/packaged evidence drift')
    stock=(inputs/'packaged-stock-acceptance.txt').read_text()
    for marker in ('PASS PACKAGED STOCK ACCEPTANCE (exact candidate app, disposable fixture CA derivative); synthetic devices only, production signed archive/upgrade/hardware/formal release NOT tested','PASS actual activated /app matches immutable app and operator CIDR/10s reconciliation, nonroot policy','CONTROL_FIXTURE_OBSERVATION attempts=1 writes=1 blocked=true readback=true','PASS CONTROL default-deny no write ack-timeout-no-write-not-permission-denial'):
        require(marker in stock,'actual stock gate absent')
    source_raw=subprocess.check_output(['git','-C',str(source_repo),'show',SOURCE+':plugin-catalog-entry.example.json'])
    require(source_raw==(inputs/'source-template.raw.json').read_bytes(),'exact Git source raw template bytes changed')
    verify_template_provenance(source_raw,(inputs/'catalog-template.review-only.json').read_bytes(),h)
    for name,sha in h['source_license_sha256'].items():
        require(hashlib.sha256(subprocess.check_output(['git','-C',str(source_repo),'show',SOURCE+':'+name])).hexdigest()==sha,'exact source notice drift')
    for a,img in h['images'].items():
        row=next(x for x in pkg['platforms'] if x['platform']=='linux/'+a);p=archives/img['release_asset']
        require(img['release_asset']==plugin_bundle._release_image_name(ID,a) and row['manifest_digest']==img['manifest_id'] and row['config_digest']==img['image_id'] and row['app_sha256']=='sha256:'+img['app_sha256'],'package image/app evidence drift')
        require(img['license_file_sha256']=={'licenses/'+k:v.removeprefix('sha256:') for k,v in row['licenses'].items()} and len(img['license_file_sha256'])==19,'package license drift')
        prior.verify_asset(p,{'sha256':img['image_archive_sha256'],'size':img['image_archive_size']})
        meta=image_metadata(p,a,ID,repo_tag=img['repo_tag']);require(all(meta[k]==img[k] for k in meta),'archive metadata drift')
        v104.verify_candidate_archive(h,a,p)
        require(shared.app_digest(p)==img['app_sha256'],'candidate app changed')
    require(canonical(h)==CANDIDATE_SEMANTIC,'exact candidate semantic drift')
    return h
def _plan_catalogs(bases,inventory,h,revision,now):
    # Pure transform; production caller must bind exact authorized revision.
    require(prior.hex40(revision) and int(revision,16)!=0 and type(now)is int,'exact installer revision and publication time')
    require(set(bases)==set(SIGNED),'exact four verified candidate/public-identical variants')
    require(canonical(inventory)==INVENTORY_SEMANTIC and canonical(h)==CANDIDATE_SEMANTIC,'candidate/inventory reviewed semantic drift')
    targets={img['release_asset']:{'sha256':img['image_archive_sha256'],'size':img['image_archive_size']} for img in h['images'].values()}
    require(set(targets)=={plugin_bundle._release_image_name(ID,a) for a in ARCHES} and set(targets)<=set(inventory) and len(inventory)==192,'exact two target archives')
    retained={n:v for n,v in inventory.items() if n not in targets}
    require(len(retained)==190 and sum(n.endswith('.tar') for n in retained)==188 and sum(n.startswith('tp-agent-linux-') for n in retained)==2,'wrong retained scope')
    result={}
    for (a,s),old in bases.items():
        require(canonical(old)==SIGNED[a,s][2] and old['published_at']<now<old['expires_at'],'private baseline changed or invalid window')
        c=copy.deepcopy(old);e=next(x for x in c['plugins'] if x['id']==ID);t=h['template'];runtime_contract(e,t);img=h['images'][a]
        image=img['image_id' if s=='classic' else 'manifest_id']
        require(prior.image_id(image) and img['image_id']!=img['manifest_id'] and image!=e['image_id'] and img['image_archive_sha256']!=e['image_archive_sha256'],'must replace predecessor')
        e.update(version='1.0.2',source_commit=SOURCE,installer_commit=revision,image_id=image,image_archive_sha256=img['image_archive_sha256'],image_archive_size=img['image_archive_size'],display_name=t['display_name'],description=t['description'])
        e['platform']['service_plugin']['name']=t['platform']['service_plugin']['name'];e['platform']['service_plugin']['description']=t['platform']['service_plugin']['description'];plugin_catalog.check_entry(e)
        c.update(release_tag=NEW_TAG,version=NEW_VERSION,published_at=now)
        require([x for x in c['plugins'] if x['id']!=ID]==[x for x in old['plugins'] if x['id']!=ID] and len(c['plugins'])==95 and [x['id'] for x in c['plugins']]==[x['id'] for x in old['plugins']],'unexpected retained entry/order change')
        require({k:v for k,v in c.items() if k not in ('plugins','release_tag','version','published_at')}=={k:v for k,v in old.items() if k not in ('plugins','release_tag','version','published_at')},'unrelated envelope changed')
        plugin_catalog.validate_catalog_bundle(c);result[a,s]=c
    for a in ARCHES:
        c,d=[result[a,s] for s in prior.STORES]
        require([{k:v for k,v in x.items() if k!='image_id'} for x in c['plugins']]==[{k:v for k,v in x.items() if k!='image_id'} for x in d['plugins']],'store variants differ beyond image ID')
    return result,retained
def plan_catalogs(bases,inventory,h,revision,now):
    require(revision==PREVIEW_REVISION,'review-only exact current installer revision')
    return _plan_catalogs(bases,inventory,h,revision,now)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--review-inputs',type=Path,required=True);p.add_argument('--source-repo',type=Path,required=True);p.add_argument('--archives',type=Path,required=True)
    a=p.parse_args()
    require(git(HERE,'rev-parse','HEAD')==PREVIEW_REVISION and git(HERE,'rev-parse','HEAD^{tree}')==PREVIEW_TREE,'wrong official installer tooling base')
    hold=shared.strict_json(HERE/'packaging/v111-p059-public-baseline-HOLD.json')
    require(hold['state']=='HOLD_V111_ROOT_REVIEW_AND_DRAFT_APPROVAL' and hold['prior_public_promotion_receipt_sha256']==PUBLIC_RECEIPT and hold['default_pages_commit']==PREVIEW_REVISION and hold['default_pages_gate_sha256']==PAGES_RECEIPT and not any(k in hold for k in ('draft_id','root_review_receipt_sha256')),'review-only HOLD must not contain release pins')
    b,i=load_review_baseline(a.review_inputs);h=target(a.review_inputs,a.source_repo,a.archives)
    import plan_v111_p059 as signer
    require(hold['preceding_raw_stock_gate_sha256']==signer.RAW_GATE_SHA and hold['preceding_raw_stock_runs']=={k:v['run'] for k,v in signer.RAW_STOCK.items()},'wrong actual predecessor raw gate')
    require(digest(a.review_inputs/'root-v110-both-raw-stock-gates.json')==signer.RAW_GATE_SHA,'actual root raw gate file drift')
    baseline=HERE/'packaging/v111-p059-baseline-lock.json'
    l,bb=signer.base(baseline,a.review_inputs/'actual-v110-default-pages',a.review_inputs/'stock-public.pem',digest(baseline))
    require(bb==b and l['previous_assets']==shared.strict_json(HERE/'tools/testdata/tp819-v110/p059/actual-public-assets.json'),'actual local baseline lock drift')
    result,retained=plan_catalogs(b,i,h,PREVIEW_REVISION,int(time.time()))
    print(json.dumps({'state':'PUBLIC_RELEASE_DEFAULT_PAGES_RAW_STOCK_VERIFIED_V111_REVIEW_ONLY','actual_v110_private_signer_receipt':PRIVATE_RECEIPT,'actual_v110_public_release_id':501276932,'actual_v110_public_receipt':PUBLIC_RECEIPT,'actual_v110_default_pages_commit':PREVIEW_REVISION,'actual_v110_default_pages_run':52362522367,'actual_v110_default_pages_gate_sha256':PAGES_RECEIPT,'actual_v110_preceding_raw_stock_gate_sha256':signer.RAW_GATE_SHA,'actual_v110_raw_stock_runs':{k:v['run'] for k,v in signer.RAW_STOCK.items()},'reviewed_target':ID,'proposed_tag':NEW_TAG,'proposed_version':NEW_VERSION,'review_preview_revision':PREVIEW_REVISION,'unchanged_entries_per_variant':94,'retained_archives':188,'retained_agents':2,'replacement_archives':2,'retained_assets_semantic_sha256':canonical(retained),'variants':sorted(prior.catalog_name(x,y) for x,y in result),'note':'Actual v110 public release, DEFAULT Pages and both preceding raw stock audited; v111 local baseline/prelock evidence exists, but no v111 draft ID, signing lock/approval, unsigned or signed output.'},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
