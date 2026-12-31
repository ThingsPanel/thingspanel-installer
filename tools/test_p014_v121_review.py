"""Local review/lock validation only. Never calls remote staging/signing or runs containers."""
import copy,os,pathlib,shutil,subprocess,sys,tempfile,time,unittest
from unittest.mock import patch
import plan_p014_v121 as plan
import stage_p014_v121 as stage

class Review(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.x=plan.candidate_lock();cls.temp=tempfile.TemporaryDirectory();cls.trust=pathlib.Path(cls.temp.name)/'stock-root.pem'
  cls.trust.write_bytes(subprocess.check_output([sys.executable,'-c','import sys;sys.path.insert(0,"config/native");import update;sys.stdout.buffer.write(update.PLUGIN_TRUST_PEM)'],cwd=plan.ROOT))
  cls.baseline_fixture=plan.ROOT/'tools/testdata/tp819-v120/plugins/connectors'
  # Historical signed v120 baseline independent of the mutable default.
  # Keep planner/stager production active-path checks unchanged.
  with patch.object(plan,'BASE',cls.baseline_fixture):
   cls.b=plan.baselines(cls.x,cls.trust)
 @classmethod
 def tearDownClass(cls):cls.temp.cleanup()
 def test_historical_signed_baseline_drift_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)
   for f in self.baseline_fixture.iterdir():shutil.copyfile(f,p/f.name)
   wrong=p/'catalog-linux-amd64.json'
   wrong.write_bytes(wrong.read_bytes()+b'\n')
   with patch.object(plan,'BASE',p),self.assertRaises(ValueError):plan.baselines(self.x,self.trust)
 def test_actual_evidence_and_inventory(self):
  p=stage.expected_binary(self.x);want=stage.candidate_pins(self.x)
  self.assertEqual(len(p),202);self.assertEqual(len(want),2);self.assertEqual(len(self.x['previous_release']['assets']),210)
  keep={n for n in p if n not in want};prev=self.x['previous_release']['assets'];self.assertEqual(len(keep),200);self.assertTrue(all(p[n]==prev[n] for n in keep))
 def test_only_one_entry_changed(self):
  out=plan.planned(self.x,self.b,plan.INITIAL,int(time.time()));self.assertEqual(set(out),plan.FILES)
  for n,d in out.items():
   old=self.b[n];self.assertEqual(plan.other99(d),plan.other99(old));self.assertEqual(d['agent_sha256'],old['agent_sha256']);self.assertEqual(d['expires_at'],old['expires_at']);self.assertEqual(d['version'],'1.6.17')
   a=next(e for e in old['plugins'] if e['id']==plan.ID);b=next(e for e in d['plugins'] if e['id']==plan.ID)
   self.assertEqual(b['version'],'1.0.4');self.assertTrue({k for k in set(a)|set(b) if a.get(k)!=b.get(k)}<=plan.ALLOWED)
 def test_invalid_revision_or_unrelated_drift_rejected(self):
  b=copy.deepcopy(self.b);one=next(iter(b.values()));other=next(e for e in one['plugins'] if e['id']!=plan.ID);other['display_name']='changed'
  with self.assertRaises(ValueError):plan.planned(self.x,b,plan.INITIAL,int(time.time()))
  with self.assertRaises(ValueError):plan.planned(self.x,self.b,'not-a-commit',int(time.time()))
 def test_candidate_or_prior_asset_drift_rejected(self):
  actual=plan.load
  def fake(path):
   o=actual(path)
   if path==plan.LOCK:o['candidate']['images']['amd64']['app_sha256']='0'*64
   return o
  with patch.object(plan,'load',side_effect=fake):
   with self.assertRaises(ValueError):plan.candidate_lock()
  def fake_prior(path):
   o=actual(path)
   if path==plan.LOCK:next(iter(o['previous_release']['assets'].values()))['sha256']='0'*64
   return o
  with patch.object(plan,'load',side_effect=fake_prior):
   with self.assertRaises(ValueError):plan.candidate_lock()
 def test_gate_and_review_scope(self):
  review=plan.ROOT/'packaging/p014-v121-root-review.json';receipt=plan.digest(review)
  if self.x['status']==plan.HOLD:
   self.assertIsNone(self.x['draft']);self.assertIsNone(self.x['final_stock'])
   with self.assertRaises(ValueError):plan.lock()
   with self.assertRaises(ValueError):plan.final_stock_summary(self.x)
   with self.assertRaises(ValueError):stage.review(self.x,receipt)
  else:
   self.assertEqual(plan.lock(),self.x)
   with patch.dict(os.environ,{'DRAFT':str(self.x['draft']['id'])}):stage.review(self.x,receipt)
   with patch.dict(os.environ,{'DRAFT':'1'}):
    with self.assertRaises(ValueError):stage.review(self.x,receipt)
  with self.assertRaises(ValueError):stage.review(self.x,'0'*64)
 def test_candidate_archive_bytes_when_local(self):
  root=os.environ.get('TP819_V121_ARCHIVES')
  if not root:self.skipTest('local archive fixture only; official workflow separately rechecks downloaded originals')
  for a,z in self.x['candidate']['images'].items():self.assertEqual(plan.archive(pathlib.Path(root)/z['release_asset'],a,self.x),z)
if __name__=='__main__':unittest.main()
