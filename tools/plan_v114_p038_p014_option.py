"""Two-item structural preview only: exact P038 append + P014 archive-preflight HOLD replacement.
No output writer, network, signing, draft or CLI. P038-only remains independent.
"""
import copy
from build_connector_catalog import require,digest,image_metadata
import plugin_catalog,plugin_bundle,tp819_v104_catalog as v104
import plan_control_v106_catalog as shared
import plan_v114_p038_review as append
from plan_v112_p041 import read_exact
PACK=append.PACK;OPTION=PACK/'v114-p038-p014-option.HOLD.json';OPTION_SHA='cede1ab42b2df6b1ae8b14f350c7ed30f1d17fb5c311eeae3e7b644718703d40'
ID='energy-data';SOURCE='1ea8c56896980056382088bc0b9166c49cafad01';TREE='5b2539eff428e6aabb5939fd7d3084395040551b';INDEX='ghcr.io/thingspanel/thingspanel-connector-energy-data@sha256:8e17636414f5ec329cffe3becb5f2f5d565a2de11e0e0f35fb7ad8b7e1efe059'
OLD_SOURCE='f0f5a779909a7f6e3ea5e6125416bf285737a1f4';ARCHES=append.ARCHES
ALLOWED_FIELDS={'version','source_commit','installer_commit','image_id','image_archive_sha256','image_archive_size','display_name','description','platform'}

def option():
    x=read_exact(OPTION,OPTION_SHA);q=x['p014'];f=q['evidence_sha256'];require(x['schema']=='tp819-v114-p038-p014-structural-option-HOLD-v1' and x['p038_prelock_sha256']==append.PRE_SHA and q['task']=='P014' and q['id']==ID and q['version']=='1.0.2' and q['source_commit']==SOURCE and q['source_tree']==TREE and q['public_index']==INDEX and q['build_run']==52438361618 and q['archive_preflight_pass'] is True,'exact P014 option scope drift')
    require(q['final_raw_stock_evidence'] is None and q['final_fixture_stock_evidence'] is None and q['formal_handoff'] is None and x['signing_authorized'] is False and x['market'] is False,'preflight is not final stock or signing proof')
    require(x['planned_scope']=={'additions':[append.ID],'replacement_ids':[ID],'retained_entries':96,'resulting_entries':98,'retained_image_agent_assets':194,'candidate_image_assets':4,'new_catalog_signature_assets':8,'total_release_assets':206},'two-item structural scope drift')
    p=read_exact(PACK/'v114-p014-original-preflight.HOLD.json',f['v114-p014-original-preflight.HOLD.json']);v=read_exact(PACK/'v114-p014-candidate-evidence.json',f['v114-p014-candidate-evidence.json']);t=read_exact(PACK/'v114-p014-catalog-template.review-only.json',f['v114-p014-catalog-template.review-only.json']);s=read_exact(PACK/'v114-p014-source-template.exact.json',f['v114-p014-source-template.exact.json']);b=read_exact(PACK/'v114-p014-v113-baseline-entry-proof.json',f['v114-p014-v113-baseline-entry-proof.json'])
    require(p['schema']=='tp819-p014-v102-exact-archive-preflight-v1' and p['source_commit']==v['source']==SOURCE and p['source_tree']==v['tree']==TREE and p['public_index']==v['image']==INDEX and v['version']=='1.0.2' and set(p['images'])==set(v['architectures'])==set(ARCHES),'preflight/registry exact corrected source identity')
    require(p['prior_held_indexes']==['sha256:c06a0ead191e21af1958a7056401a10b99033c73d4b5b6c4fa2a3871325cd9ce','sha256:f7d0fa01cdb45dd4df4e4769b69abd178e5500966495c14db492a38a3e440752'] and p['previous_approved_index']=='sha256:4a5467b99abac8c6109ad3da276e8bdfa28c7c8afe87981f955c58d0f574dd01','held old packages cannot be used')
    for a in ARCHES:
        im=p['images'][a];q0=v['architectures'][a];require(im['actual_user']==im['required_user']==q0['user']=='65534:65534' and q0['entrypoint']==['/app'] and q0['pulled_exact'] is True and im['manifest_id']==q0['child_digest'] and im['image_id']==q0['config_digest'] and im['app_sha256']==q0['app_sha256'] and im['diff_ids']==q0['diff_ids'] and im['license_file_sha256']=={'licenses/'+k:z for k,z in q0['licenses_sha256'].items()} and len(im['license_file_sha256'])==12,'corrected immutable image/UID/license drift')
    require(t['id']==s['id']==ID and t['version']=='1.0.2' and s['version']=='1.0.0' and t['source_commit']==SOURCE and t['image_id']==p['images']['arm64']['image_id'] and t['image_platform']=='linux/arm64' and 'installer_commit' not in t,'review-only derived template drift')
    # Source historical sample CIDR is not an installation default. Only exact existing signed
    # runtime config from each baseline entry may be carried forward below.
    require('ENERGY_DATA_ALLOWED_CIDRS=192.0.2.10/32' in s['env'] and all(not e.startswith('ENERGY_DATA_ALLOWED_CIDRS=') for e in t['env']) and t['env_user']['ENERGY_DATA_ALLOWED_CIDRS']['required'] is True and t['env_user']['ENERGY_DATA_ALLOWED_CIDRS']['secret'] is False and 'default' not in t['env_user']['ENERGY_DATA_ALLOWED_CIDRS'],'operator CIDR contract drift')
    return x,p,t

def verify_replacement_archive(p,images):
    for a,im in p['images'].items():
        f=images/im['release_asset'];m=image_metadata(f,a,ID,repo_tag=im['repo_tag']);require(all(m[k]==im[k] for k in m),'exact P014 corrected archive mismatch');v104.verify_candidate_archive({'id':ID,'images':p['images']},a,f);require(shared.app_digest(f)==im['app_sha256'],'corrected executable mismatch')

def image_plan(pre,h,p):
    base={n:v for n,v in append.pins(pre).items() if n.endswith('.tar') or n.startswith('tp-agent-linux-')};new_append=append.chosen(h);repl={im['release_asset']:{'sha256':im['image_archive_sha256'],'size':im['image_archive_size']} for im in p['images'].values()};require(len(base)==196 and len(new_append)==len(repl)==2 and set(repl)=={plugin_bundle._release_image_name(ID,a) for a in ARCHES} and set(repl)<=set(base) and not set(new_append)&set(base),'only P014 archive replacement and P038 addition allowed')
    keep={n:v for n,v in base.items() if n not in repl};require(len(keep)==194,'wrong retained asset count');return {'retained_inputs':keep,'candidate_inputs':{**repl,**new_append},'all_image_agent_inputs':{**keep,**repl,**new_append},'total_release_assets':206}

def normalized_platform(x):
    v=copy.deepcopy(x);v['service_plugin'].pop('name');v['service_plugin'].pop('description');return v

def planned(bases,h,t,p,pt,revision,published):
    # Pure structural preview, no write. Use the exact P038-only output then update
    # only the existing P014 index. Independent release gate still fails closed.
    out=append.planned(bases,h,t,revision,published)
    for (a,s),c in out.items():
        old=bases[a,s];ids=[e['id'] for e in old['plugins']];require(ids.count(ID)==1,'expected existing energy-data exactly once');i=ids.index(ID);e=old['plugins'][i];require(e['version']=='1.0.1' and e['source_commit']==OLD_SOURCE,'existing P014 baseline source mismatch')
        require(all(pt[k]==e[k] for k in ('id','kind','delivery','entrypoint','args','env','env_user','health','identity')) and normalized_platform(pt['platform'])==normalized_platform(e['platform']),'P014 runtime configuration drift')
        require(pt['display_name']=='能源服务时序 [energy-data]' and pt['description']=='Energy data series, forecasts and operator-configured Tempo tariff periods' and pt['platform']['service_plugin']['name']==pt['display_name'] and pt['platform']['service_plugin']['description']==pt['description'],'approved narrow user-facing scope drift')
        im=p['images'][a];n=copy.deepcopy(pt);n.update(image_id=im['manifest_id'] if s=='containerd' else im['image_id'],image_platform='linux/'+a,image_archive_sha256=im['image_archive_sha256'],image_archive_size=im['image_archive_size'],source_commit=SOURCE,installer_commit=revision);plugin_catalog.check_entry(n);require({k for k in set(n)|set(e) if n.get(k)!=e.get(k)}<=ALLOWED_FIELDS,'unexpected P014 metadata changes');c['plugins'][i]=n
        require([v for v in c['plugins'][:97] if v['id']!=ID]==[v for v in old['plugins'] if v['id']!=ID] and len(c['plugins'])==98 and c['plugins'][-1]['id']==append.ID,'unexpected non-target change');plugin_catalog.validate_catalog_bundle(c)
    return out

def publication_gate(pre,x):
    require(x['p014']['final_raw_stock_evidence'] is not None and x['p014']['final_fixture_stock_evidence'] is not None and x['p014']['formal_handoff'] is not None,'HOLD exact corrected P014 actual raw/fixture stock gates + formal root-reviewed handoff absent')
    append.publication_gate(pre)
    require(False,'HOLD final two-item independent approval absent')
