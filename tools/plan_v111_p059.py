"""Exact activated v110 -> P059-only v111 pure plan for a separately approved signer.

No remote/network/signing function and no production lock here. Future caller
must pin actual independently approved baseline lock bytes, raw stock proof
receipts, numeric candidate asset IDs and authorized installer revision.
"""
import copy
from pathlib import Path
import plan_v111_p059_review as review
import replace_modbus_v103_catalog as prior
import plan_control_v106_catalog as shared
from build_connector_catalog import ARCHES,require,digest
import plugin_bundle

ID=review.ID
NEW_TAG=review.NEW_TAG
NEW_VERSION=review.NEW_VERSION
ARCHES=ARCHES
RAW_GATE_SHA='b6b9cd34ff4e5e3c1075de70ab23451ab679ad37b399fdfa0ec3d1553dbc30af'
RAW_STOCK={
 'P019':{'run':52363211495,'attempt':1,'head_sha':'55af777c01ba4661beeca672339062589432ca50','workflow':'.github/workflows/tp819-v104-p001-official-smoke.yml','artifact_id':18076659564,'artifact_sha256':'2fa0ed04bec34ab6de10a1449022cb6b0e93353240d4516b2959a8648d35b857','acceptance_sha256':'80190c07cba46766de4315921f702d00d5881e54041e68af0356ccad2214d781','root_independent_receipt_sha256':RAW_GATE_SHA},
 'P045':{'run':52363203727,'attempt':1,'head_sha':'5d267343cb791f7e83ce316f9b1dc80a39f92175','workflow':'.github/workflows/tp819-v104-p001-official-smoke.yml','artifact_id':18079431525,'artifact_sha256':'8c2adf15eafb5a18803164138c60da62927b80a26b93615a8c099b80c00ec6f9','acceptance_sha256':'a1ea61950bd7e9e6ada4a30b35de75872a6a6137c409825bcaa6d003b15c6907','root_independent_receipt_sha256':RAW_GATE_SHA}
}
def _stock_gates(gates):
    require(gates==RAW_STOCK,'both exact actual preceding raw signed stock gates required')
    fields={'run','attempt','head_sha','workflow','artifact_id','artifact_sha256','acceptance_sha256','root_independent_receipt_sha256'}
    for row in gates.values():
        require(set(row)==fields,'exact preceding raw stock evidence fields required')
        require(all(type(row[k]) is int and row[k]>0 for k in ('run','attempt','artifact_id')),'invalid actual preceding run/artifact identity')
        require(prior.hex40(row['head_sha']) and int(row['head_sha'],16)!=0 and row['workflow']=='.github/workflows/tp819-v104-p001-official-smoke.yml','wrong preceding raw stock workflow/head')
        require(all(prior.hex64(row[k]) and int(row[k],16)!=0 for k in ('artifact_sha256','acceptance_sha256','root_independent_receipt_sha256')),'missing exact preceding raw stock evidence')
    require(gates['P019']['run']!=gates['P045']['run'] and gates['P019']['artifact_id']!=gates['P045']['artifact_id'],'independent preceding raw signed stock runs required')

def base(lock_path,bdir,trust,approved_lock_sha):
    # approved_lock_sha must be bound to the separate, future root signer
    # receipt. This planner deliberately provides no lock/approval values.
    prior.regular(lock_path);require(prior.hex64(approved_lock_sha) and int(approved_lock_sha,16)!=0 and digest(lock_path)==approved_lock_sha,'HOLD exact root-reviewed baseline lock required')
    lock=shared.strict_json(lock_path)
    require(lock['schema']=='tp819-v111-p059-baseline-lock-v1' and lock['previous_release_id']==501276932 and lock['previous_tag']==review.PREVIOUS_TAG and lock['previous_version']==review.PREVIOUS_VERSION and lock['release_tag']==NEW_TAG and lock['catalog_version']==NEW_VERSION,'wrong exact public v110 -> v111 identity')
    require(lock['previous_release_target']==review.V110_RELEASE_TARGET and lock['base_pages_commit']==review.PREVIEW_REVISION and lock['base_pages_run']==52362522367 and lock['public_promotion_receipt_sha256']==review.PUBLIC_RECEIPT and lock['default_pages_gate_sha256']==review.PAGES_RECEIPT,'wrong exact activated v110 gate')
    require(lock['stock_public_root_sha256']==prior.TRUST,'wrong stock public root')
    _stock_gates(lock['preceding_default_stock_gates'])
    root=lock_path.with_name('v111-p059-preceding-raw-stock-gates.json');prior.regular(root)
    require(digest(root)==RAW_GATE_SHA,'exact root predecessor raw gate receipt changed')
    r=shared.strict_json(root)
    require(r['pages_commit']==review.PREVIEW_REVISION and r['pages_run']==52362522367 and r['pages_gate_sha256']==review.PAGES_RECEIPT and r['public_release_id']==501276932 and r['release_tag']==review.PREVIOUS_TAG and set(r['verified_raw_stock'])==set(RAW_STOCK),'root predecessor gate scope drift')
    for name,p in RAW_STOCK.items():
        x=r['verified_raw_stock'][name]
        require(x['conclusion']=='success' and x['head']==p['head_sha'] and all(x[k]==p[k] for k in ('run','artifact_id','artifact_sha256','acceptance_sha256')),'root predecessor raw gate proof drift')
    b,_=review.load_exact_catalogs(bdir,trust,lock['previous_assets'])
    require(set(lock['baselines'])==set(lock['previous_target_entries'])=={f'linux/{a}/{s}' for a,s in b},'wrong exact variant lock scope')
    for (a,s),c in b.items():
        pin=lock['baselines'][f'linux/{a}/{s}']
        require(pin=={'catalog_sha256':review.SIGNED[a,s][0],'signature_sha256':review.SIGNED[a,s][1],'agent_sha256':c['agent_sha256']},'baseline pin mismatch')
        require(lock['previous_target_entries'][f'linux/{a}/{s}']==next(e for e in c['plugins'] if e['id']==ID),'P059 predecessor lock mismatch')
    return lock,b

def _inventory(lock):
    actual=lock['previous_assets']
    require(review.canonical(actual)==review.PUBLIC_ASSETS_SEMANTIC,'actual v110 200 asset metadata drift')
    inventory={n:copy.deepcopy(v) for n,v in actual.items() if n.endswith('.tar') or n.startswith('tp-agent-linux-')}
    require(len(inventory)==192 and review.canonical(inventory)==review.INVENTORY_SEMANTIC,'wrong exact archive/Agent inventory')
    return inventory

def target_pins(h):
    require(review.canonical(h)==review.CANDIDATE_SEMANTIC,'exact candidate semantic drift')
    targets={img['release_asset']:{'sha256':img['image_archive_sha256'],'size':img['image_archive_size']} for img in h['images'].values()}
    require(set(targets)=={plugin_bundle._release_image_name(ID,a) for a in ARCHES},'exact two P059 archive replacements')
    return targets

def plan_catalogs(lock,bases,h,m,revision,now):
    require(review.canonical(m)==review.MANIFEST_SEMANTIC,'exact free stop-only candidate manifest drift')
    target_pins(h)
    result,_=review._plan_catalogs(bases,_inventory(lock),h,revision,now)
    return result

def verify_inventory(lock,h,images):
    prior.directory(images)
    expected=_inventory(lock);targets=target_pins(h)
    require(set(targets)<=set(expected) and {p.name for p in images.iterdir()}==set(expected),'exact 192 archive/Agent files required')
    require(sum(n.endswith('.tar') and n not in targets for n in expected)==188 and sum(n.startswith('tp-agent-linux-') for n in expected)==2,'wrong retained scope')
    for n,pin in expected.items():prior.verify_asset(images/n,targets.get(n,pin))
    return {'replaced_archives':2,'retained_archives':188,'retained_agents':2}
