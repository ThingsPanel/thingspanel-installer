"""Offline exact P001 plan and draft gate tests; never sign, stage or contact GitHub."""
import copy, json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import plan_http_poll_v109 as p
import stage_http_poll_v109_draft as s

class ExactP001(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).resolve().parents[1]
        sys.path.insert(0,str(root/'config/native'))
        import update
        cls.temp=tempfile.TemporaryDirectory()
        trust=Path(cls.temp.name)/'root.pem';trust.write_bytes(update.PLUGIN_TRUST_PEM)
        cls.lock,cls.b=p.base(bdir=root/'tools/testdata/tp819-v108/plugins/connectors',trust=trust)
        cls.h=json.loads((root/'packaging/http-poll-v109-handoff.json').read_text())
        cls.m=json.loads((root/'packaging/http-poll-v109-market-manifest.json').read_text())
        cls.pre=json.loads(s.PRELOCK.read_text())
        cls.now=next(iter(cls.b.values()))['published_at']+1
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def plan(self,h=None,m=None):
        return p.plan_catalogs(self.lock,self.b,h or self.h,m or self.m,'e'*40,self.now)
    def test_exact_real_candidate_one_entry(self):
        self.assertEqual(p.digest(s.PRELOCK),s.PRELOCK_SHA)
        self.assertEqual(p.digest(p.LOCK),p.BASE_PIN)
        self.assertEqual(self.pre['archives'],self.h['images'])
        result=self.plan()
        self.assertEqual(len(result),4)
        for (a,store),cat in result.items():
            b=self.b[(a,store)]
            self.assertEqual([e for e in cat['plugins'] if e['id']!=p.ID],[e for e in b['plugins'] if e['id']!=p.ID])
            self.assertEqual(next(e for e in cat['plugins'] if e['id']=='shelly-local')['version'],'1.0.3')
            e=next(x for x in cat['plugins'] if x['id']==p.ID)
            self.assertEqual(e['version'],'1.1.1');self.assertEqual(e['image_id'],self.h['images'][a]['image_id' if store=='classic' else 'manifest_id'])
            self.assertEqual(cat['expires_at'],b['expires_at'])
            self.assertEqual(e['env_user'],next(x for x in b['plugins'] if x['id']==p.ID)['env_user'])
        self.assertEqual(len(self.lock['previous_assets']),200)
    def test_reject_runtime_drift(self):
        for change in (lambda t:t['env'].__setitem__(-1,'SERVICE_SYNC_INTERVAL=5s'),lambda t:t['env_user']['HTTP_POLL_ALLOWED_CIDRS'].update(default='0.0.0.0/0'),lambda t:t['platform'].update(binding='other'),lambda t:t.update(display_name='unverified controls')):
            h=copy.deepcopy(self.h);change(h['template'])
            with self.assertRaises(ValueError):self.plan(h)
    def test_reject_wrong_source_or_missing_arch(self):
        h=copy.deepcopy(self.h);h['source_commit']=p.OLD_SOURCE
        with self.assertRaises(ValueError):self.plan(h)
        h=copy.deepcopy(self.h);h['images'].pop('arm64')
        with self.assertRaises(ValueError):self.plan(h)
    def test_missing_approval_holds_before_network(self):
        with tempfile.TemporaryDirectory() as d, patch.object(s,'LOCK',Path(d)/'missing.json'),patch.object(s.staging,'gh_json') as remote:
            argv=['stage_http_poll_v109_draft.py','prepare','--revision','e'*40,'--approved-revision','e'*40,'--authorized-tag',s.TAG,'--draft','100','--review-receipt','a'*64,'--out',d+'/out','--images',d+'/images','--trust-root',d+'/trust']
            with patch.object(sys,'argv',argv), self.assertRaises(ValueError):s.main()
            remote.assert_not_called()
    def test_live_exact_proof_validation(self):
        def both(proof):
            return [{'id':proof['run'],'head_sha':proof['head_sha'],'path':proof['workflow'],'run_attempt':1,'status':'completed','conclusion':'success'},
                    {'id':proof['artifact_id'],'expired':False,'digest':'sha256:'+proof['artifact_sha256'],'workflow_run':{'id':proof['run'],'head_sha':proof['head_sha']}}]
        responses=[r for q in self.pre['proofs'] for r in both(q)]
        with patch.object(s.staging,'gh_json',side_effect=responses):s.live_proofs(self.pre)
        responses[-1]['digest']='sha256:'+'0'*64
        with patch.object(s.staging,'gh_json',side_effect=responses),self.assertRaises(ValueError):s.live_proofs(self.pre)
    def test_workflow_exact_dispatch(self):
        w=(s.ROOT/'.github/workflows/http-poll-v109-draft-signing.yml').read_text()
        self.assertIn('workflow_dispatch:',w)
        self.assertNotIn('  push:',w);self.assertNotIn('  pull_request:',w)
        self.assertEqual(w.count("inputs.authorized_release_tag == 'plugin-connectors-v1.0.9'"),3)
        self.assertEqual(w.count("github.repository == 'ThingsPanel/thingspanel-installer'"),3)
        self.assertEqual(w.count('inputs.approved_revision == github.sha'),3)
if __name__=='__main__':unittest.main()
