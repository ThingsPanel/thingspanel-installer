"""Offline authorized release scope tests. No remote network, archive uploads or signing."""
import copy, json, os, pathlib, shutil, subprocess, sys, tempfile, time, unittest
from unittest.mock import patch
import plan_p014_v120 as plan
import stage_p014_v120 as stage

class ReviewedScope(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.x=plan.lock();cls.temp=tempfile.TemporaryDirectory();cls.trust=pathlib.Path(cls.temp.name)/'root.pem'
  cls.trust.write_bytes(subprocess.check_output([sys.executable,'-c','import sys;sys.path.insert(0,"config/native");import update;sys.stdout.buffer.write(update.PLUGIN_TRUST_PEM)'],cwd=plan.ROOT))
  cls.baseline_fixture=plan.ROOT/'tools/testdata/tp819-v117/plugins/connectors'
  # The signed v117 receipts are historical. The default catalog path is
  # expected to advance; keep the production planner's strict active-path gate
  # intact, and supply the immutable historical files only to these tests.
  with patch.object(plan,'BASE',cls.baseline_fixture):
   cls.bases=plan.baselines(cls.x,cls.trust)
 @classmethod
 def tearDownClass(cls):cls.temp.cleanup()
 def test_historical_signed_baseline_drift_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)
   for f in self.baseline_fixture.iterdir():shutil.copyfile(f,p/f.name)
   wrong=p/'catalog-linux-amd64.json'
   wrong.write_bytes(wrong.read_bytes()+b'\n')
   with patch.object(plan,'BASE',p),self.assertRaisesRegex(ValueError,'signed baseline bytes drift'):
    plan.baselines(self.x,self.trust)
 def test_actual_evidence_and_inventory(self):
  self.assertEqual(len(stage.expected_binary(self.x)),202)
  self.assertEqual(len(stage.candidate_pins(self.x)),2)
  self.assertEqual(len(self.x['previous_release']['assets']),210)
 def test_only_one_entry_changed(self):
  out=plan.planned(self.x,self.bases,'1'*40,int(time.time()));self.assertEqual(set(out),plan.FILES)
  for n,b in out.items():
   old=self.bases[n];self.assertEqual(plan.other99(b),plan.other99(old));self.assertEqual(b['agent_sha256'],old['agent_sha256']);self.assertEqual(b['expires_at'],old['expires_at']);self.assertEqual(b['version'],'1.6.16')
   a=next(e for e in old['plugins'] if e['id']==plan.ID);v=next(e for e in b['plugins'] if e['id']==plan.ID)
   self.assertEqual(v['version'],'1.0.3');self.assertTrue({k for k in set(a)|set(v) if a.get(k)!=v.get(k)}<=plan.ALLOWED)
 def test_unrelated_drift_rejected(self):
  b=copy.deepcopy(self.bases);one=next(iter(b.values()));other=next(e for e in one['plugins'] if e['id']!=plan.ID);other['display_name']='changed'
  with self.assertRaises(ValueError):plan.planned(self.x,b,'1'*40,int(time.time()))
 def test_draft_and_review_scope(self):
  receipt=plan.digest(plan.ROOT/'packaging/p014-v120-root-review.json')
  with patch.dict(os.environ,{'DRAFT':str(self.x['draft']['id'])}):
   stage.review(self.x,receipt)
   with self.assertRaises(ValueError):stage.review(self.x,'0'*64)
  with patch.dict(os.environ,{'DRAFT':'1'}):
   with self.assertRaises(ValueError):stage.review(self.x,receipt)
 def test_invalid_revision_rejected(self):
  with self.assertRaises(ValueError):plan.planned(self.x,self.bases,'not-a-commit',int(time.time()))
 def test_both_releases_preserve_actual_id_set(self):
  p=stage.expected_binary(self.x);keep={n for n in p if n not in stage.candidate_pins(self.x)};prev=self.x['previous_release']['assets'];self.assertEqual(len(keep),200)
  self.assertTrue(all(p[n]==prev[n] for n in keep))
if __name__=='__main__':unittest.main()
