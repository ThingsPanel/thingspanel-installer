"""P045-only draft gates; no real upload, dispatch, signing, or network by tests."""
import copy,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import stage_shelly_v108_draft as s
import plan_shelly_v108 as p

class DraftGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=json.loads(p.LOCK.read_text())
        cls.pre=json.loads(s.PRELOCK.read_text())

    def test_missing_approved_lock_holds_before_all_network(self):
        with tempfile.TemporaryDirectory() as t, patch.object(s,'LOCK',Path(t)/'absent.json'), patch.object(s.staging,'gh_json') as remote:
            argv=['stage_shelly_v108_draft.py','prepare','--revision','f'*40,'--approved-revision','f'*40,'--authorized-tag',s.TAG,'--draft','100','--review-receipt','a'*64,'--out',t+'/out','--images',t+'/images','--trust-root',t+'/trust']
            with patch.object(sys,'argv',argv), self.assertRaises(ValueError):s.main()
            remote.assert_not_called()
            with self.assertRaises((ValueError,FileNotFoundError)):s.review('a'*64)
            remote.assert_not_called()

    def test_observed_arch_and_source_pins(self):
        self.assertEqual(p.digest(s.PRELOCK),s.PRELOCK_SHA)
        self.assertEqual(self.pre['source_commit'],s.SOURCE)
        self.assertEqual(self.pre['public_index'],s.INDEX)
        self.assertEqual(self.pre['packaged_stock_run'],s.STOCK)
        self.assertEqual(self.pre['packaged_stock_proof']['head_sha'],s.HARNESS)
        self.assertEqual(self.pre['packaged_stock_proof']['packaged_source_commit'],s.SOURCE)
        self.assertNotEqual(s.HARNESS,s.SOURCE)
        self.assertEqual(self.pre['prior_stock_attempt']['conclusion'],'failure')
        d=copy.deepcopy(self.pre['source_template'])
        d['delivery']='on-demand';d['platform']['network_alias']='shelly-local'
        self.assertEqual(d,self.pre['production_template'])
        self.assertEqual({a:self.pre['archives'][a]['image_archive_sha256'] for a in p.ARCHES},{
            'amd64':'9a599605e27afc84527b8afed1907d2f860ea82be6b9de8ef99fd2a435dfbac0',
            'arm64':'c0a49efe888147c41e4f9b7478a35dfe78adf6f8b9700d8c7908bd9ac4249eb0'})

    def test_old_assets_exact_ids(self):
        observed={n:{'id':pin['asset_id'],'size':pin['size'],'digest':'sha256:'+pin['sha256'],'state':'uploaded'} for n,pin in self.base['previous_assets'].items()}
        with patch.object(s.staging,'release') as release,patch.object(s.staging,'asset_inventory',return_value=observed):
            self.assertEqual(s.old_assets(self.base),observed)
            release.assert_called_once_with('500927283','plugin-connectors-v1.0.7','24e65a874bae0c4d5d09ac5ad3e64d78d472ea24',False)
            observed[next(iter(observed))]['id']+=1
            with self.assertRaises(ValueError):s.old_assets(self.base)

    def test_draft_scope_denies_old_release_and_other_tag(self):
        for draft,rows in [('500927283',[{'id':500927283,'tag_name':s.TAG}]),('999',[{'id':999,'tag_name':'unrelated'}]),('999',[{'id':999,'tag_name':s.TAG},{'id':1000,'tag_name':s.TAG}])]:
            with patch.object(s.staging,'gh_json',return_value=[rows]),patch.object(s.staging,'release') as r:
                with self.assertRaises(ValueError):s.draft_scope(draft,'e'*40)
                r.assert_not_called()
        with patch.object(s.staging,'gh_json',return_value=[[{'id':999,'tag_name':s.TAG}]]),patch.object(s.staging,'release') as r:
            s.draft_scope('999','e'*40)
            r.assert_called_once_with('999',s.TAG,'e'*40,True)

    def test_live_proof_exact_success_and_digest(self):
        b=self.pre['build_proof']; stock=self.pre['packaged_stock_proof']
        def run(p):return {'id':p['run'],'head_sha':p['head_sha'],'path':p['workflow'],'run_attempt':p['attempt'],'status':'completed','conclusion':'success'}
        def artifact(p):return {'id':p['artifact_id'],'expired':False,'digest':'sha256:'+p['artifact_sha256'],'workflow_run':{'id':p['run'],'head_sha':p['head_sha']}}
        args={'build_proof':b,'packaged_stock_proof':stock}
        with patch.object(s.staging,'gh_json',side_effect=[run(b),artifact(b),run(stock),artifact(stock)]):
            s.live_proofs(args)
        bad=artifact(stock);bad['digest']='sha256:'+'0'*64
        with patch.object(s.staging,'gh_json',side_effect=[run(b),artifact(b),run(stock),bad]):
            with self.assertRaises(ValueError):s.live_proofs(args)
        bad=run(stock);bad['conclusion']='failure'
        with patch.object(s.staging,'gh_json',side_effect=[run(b),artifact(b),bad]):
            with self.assertRaises(ValueError):s.live_proofs(args)

    def test_workflow_is_p045_only_and_dispatch_only(self):
        w=(s.ROOT/'.github/workflows/shelly-v108-draft-signing.yml').read_text()
        self.assertIn('workflow_dispatch:',w)
        self.assertNotIn('  push:',w)
        self.assertNotIn('  pull_request:',w)
        self.assertEqual(w.count('inputs.authorized_release_tag == \'plugin-connectors-v1.0.8\''),3)
        self.assertEqual(w.count("github.repository == 'ThingsPanel/thingspanel-installer'"),3)
        self.assertEqual(w.count('inputs.approved_revision == github.sha'),3)
        self.assertNotIn('stage_sessy_v107',w)
        self.assertNotIn('plugin-connectors-v1.0.7',w)
        self.assertNotIn('gh release create',w)
        self.assertNotIn('gh release edit',w)
if __name__=='__main__':unittest.main()
