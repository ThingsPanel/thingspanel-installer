"""Stage approval and identity gate offline regressions; no actual signer or draft."""
import copy,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import stage_v111_p059_draft as s

class P059Stage(unittest.TestCase):
    def test_missing_final_lock_stops_before_network(self):
        with tempfile.TemporaryDirectory() as d,patch.object(s,'LOCK',Path(d)/'missing.json'),patch.object(s.staging,'gh_json') as remote:
            argv=['stage_v111_p059_draft.py','prepare','--revision','e'*40,'--approved-revision','e'*40,'--authorized-tag',s.TAG,'--draft','100','--review-receipt','a'*64,'--out',d+'/out','--images',d+'/images','--trust-root',d+'/trust']
            with patch.object(sys,'argv',argv),self.assertRaises(ValueError):s.main()
            remote.assert_not_called()
    def test_exact_observed_prelock_and_both_raw_stock_gates(self):
        p=s.verify_prelock()
        self.assertEqual(p['prior_raw_stock_proofs'],[s.plan.RAW_STOCK[n] for n in ('P019','P045')])
        with tempfile.TemporaryDirectory() as d:
            altered=Path(d)/'prelock.json';altered.write_bytes(s.PRELOCK.read_bytes()+b' ')
            with patch.object(s,'PRELOCK',altered),self.assertRaises(ValueError):s.verify_prelock()
    def test_actual_prelock_is_not_signing_authority(self):
        with tempfile.TemporaryDirectory() as d:
            l=Path(d)/'draft-lock.json';l.write_text('{}')
            with patch.object(s,'LOCK',l),patch.object(s,'APPROVED_RECEIPT',None),patch.object(s.staging,'gh_json') as remote,self.assertRaises(ValueError):s.review('a'*64,'100')
            remote.assert_not_called()
    def test_actual_final_lock_receipt_and_private_asset_proof(self):
        with patch.object(s.staging,'gh_json') as remote:
            l=s.review(s.APPROVED_RECEIPT,s.APPROVED_DRAFT)
            self.assertEqual(l['candidate_asset_pins']['tinkerforge-warp-ws-local-image-linux-amd64.tar']['asset_id'],960430597)
            self.assertEqual(l['candidate_asset_pins']['tinkerforge-warp-ws-local-image-linux-arm64.tar']['asset_id'],960430594)
            for receipt,draft in [('a'*64,s.APPROVED_DRAFT),(s.APPROVED_RECEIPT,'501359795')]:
                with self.assertRaises(ValueError):s.review(receipt,draft)
            remote.assert_not_called()
    def test_final_lock_mutated_numeric_id_and_root_private_proof_denied(self):
        import json,shutil
        with tempfile.TemporaryDirectory() as d,patch.object(s.staging,'gh_json') as remote:
            root=Path(d)
            for p in s.LOCK.parent.glob('v111-p059-*.json'):shutil.copyfile(p,root/p.name)
            lock=root/s.LOCK.name;original=lock.read_bytes()
            v=json.loads(original);v['candidate_asset_pins']['tinkerforge-warp-ws-local-image-linux-amd64.tar']['asset_id']=999
            lock.write_text(json.dumps(v))
            with patch.object(s,'LOCK',lock),self.assertRaises(ValueError):s.review(s.APPROVED_RECEIPT,s.APPROVED_DRAFT)
            lock.write_bytes(original)
            proof=root/'v111-p059-root-independent-private-assets.json';proof.write_bytes(proof.read_bytes()+b' ')
            with patch.object(s,'LOCK',lock),self.assertRaises(ValueError):s.review(s.APPROVED_RECEIPT,s.APPROVED_DRAFT)
            remote.assert_not_called()
    def test_prior_raw_gate_pin_drift_stops_before_network(self):
        q=copy.deepcopy([s.plan.RAW_STOCK[n] for n in ('P019','P045')]);q[1]['artifact_sha256']='0'*64
        with patch.object(s.staging,'gh_json') as remote,self.assertRaises(ValueError):s.live_proofs({'proofs':s.PROOFS,'prior_raw_stock_proofs':q})
        remote.assert_not_called()
    def test_exact_actual_candidate_source_heads_and_artifacts(self):
        # Model read-only API replies for the exact observed source heads and proof pins.
        r=[{'sha':s.SOURCE,'commit':{'tree':{'sha':s.SOURCE_TREE}}},{'sha':s.MERGE,'commit':{'tree':{'sha':s.MERGE_TREE}},'parents':[{'sha':x} for x in s.MERGE_PARENTS]}]
        for allow in (s.SOURCE_DIFF,s.BUILD_DIFF):r.append({'status':'ahead','merge_base_commit':{'sha':s.SOURCE},'files':[{'status':a,'filename':n} for a,n in sorted(allow)]})
        for q in s.PROOFS:
            r.extend([{'id':q['run'],'head_sha':q['head_sha'],'path':q['workflow'],'run_attempt':q['attempt'],'status':'completed','conclusion':'success'},{'id':q['artifact_id'],'expired':False,'digest':'sha256:'+q['artifact_sha256'],'workflow_run':{'id':q['run'],'head_sha':q['head_sha']}}])
        l={'proofs':s.PROOFS,'prior_raw_stock_proofs':[]}
        with patch.object(s.staging,'gh_json',side_effect=r):s.verify_candidate_source_proofs(l)
        bad=copy.deepcopy(r);bad[2]['files'].append({'status':'modified','filename':'control.go'})
        with patch.object(s.staging,'gh_json',side_effect=bad),self.assertRaises(ValueError):s.verify_candidate_source_proofs(l)
        bad=copy.deepcopy(r);bad[-1]['digest']='sha256:'+'0'*64
        with patch.object(s.staging,'gh_json',side_effect=bad),self.assertRaises(ValueError):s.verify_candidate_source_proofs(l)
    def test_missing_prior_stock_gate_stops_before_network(self):
        with patch.object(s.staging,'gh_json') as remote,self.assertRaises(ValueError):s.live_proofs({'proofs':s.PROOFS,'prior_raw_stock_proofs':[]})
        remote.assert_not_called()
    def test_numeric_asset_identity_gate(self):
        # Synthetic IDs and digest values are isolated unit-test fixtures only.
        pin={'a':{'asset_id':101,'sha256':'a'*64,'size':1,'state':'uploaded'},'b':{'asset_id':102,'sha256':'b'*64,'size':2,'state':'uploaded'}}
        remote={n:{'id':v['asset_id'],'digest':'sha256:'+v['sha256'],'size':v['size'],'state':v['state']} for n,v in pin.items()}
        s.verify_candidate_ids(remote,pin)
        bad=copy.deepcopy(remote);bad['a']['id']=999
        with self.assertRaises(ValueError):s.verify_candidate_ids(bad,pin)
        bad=copy.deepcopy(remote);bad.pop('b')
        with self.assertRaises(ValueError):s.verify_candidate_ids(bad,pin)
    def test_workflow_exact_dispatch(self):
        w=(s.ROOT/'.github/workflows/v111-p059-draft-signing.yml').read_text()
        self.assertIn('workflow_dispatch:',w)
        self.assertNotIn('  push:',w);self.assertNotIn('  pull_request:',w)
        self.assertEqual(w.count("inputs.authorized_release_tag == 'plugin-connectors-v1.0.11'"),3)
        self.assertEqual(w.count("github.repository == 'ThingsPanel/thingspanel-installer'"),3)
        self.assertEqual(w.count('inputs.approved_revision == github.sha'),3)
if __name__=='__main__':unittest.main()
