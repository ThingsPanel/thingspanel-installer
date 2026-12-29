"""Gate-only tests of final batch draft signer, no network or signing."""
import hashlib,json,pathlib,sys,tempfile,time,unittest,shutil
from unittest import mock
import stage_v114_batch_draft as stage
import plan_v114_p038_review as a
import plan_v114_p038_p014_option as o
sys.path.insert(0,str(a.ROOT/'config/native'));import update
class Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.pre,cls.h,cls.t=a.prelock();cls.opt,cls.p,cls.pt=o.option();cls.tmp=tempfile.TemporaryDirectory();cls.trust=pathlib.Path(cls.tmp.name)/'root.pem';cls.trust.write_bytes(update.PLUGIN_TRUST_PEM);cls.bases=a.baselines(cls.pre,cls.trust,a.ROOT/'tools/testdata/tp819-v113/plugins/connectors')
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def test_actual_final_approval_absent(self):
  with mock.patch.object(stage,'APPROVED_DRAFT',None),self.assertRaisesRegex(ValueError,'HOLD'):stage.review('1','unapproved')
 def test_actual_independently_reviewed_draft_lock(self):
  l=stage.review(stage.APPROVED_DRAFT,stage.APPROVED_RECEIPT)
  self.assertEqual(l['draft_id'],501821646)
  self.assertEqual(hashlib.sha256(stage.shared.jbytes(l)).hexdigest(),'dde862e1b879b4ff2288a5014975cb244d96e64f648fb31521f423f285bd9793')
  with self.assertRaises(ValueError):stage.review('1',stage.APPROVED_RECEIPT)
  with self.assertRaises(ValueError):stage.review(stage.APPROVED_DRAFT,'0'*64)
 def test_actual_v114_default_exact_transform(self):
  with tempfile.TemporaryDirectory() as d:
   out=pathlib.Path(d)
   for f in (a.ROOT/'packaging/dali2-v115').glob('catalog-*'):shutil.copy2(f,out/f.name)
   o.verify_output(out,self.bases,self.h,self.t,self.p,self.pt,'984acd73852b80f3bd7b3d4cd9f6c58ad5c6941c',self.trust)
 def test_pure_unsigned_exact_output(self):
  with tempfile.TemporaryDirectory() as d:
   out=pathlib.Path(d)/'out';a.prior.write_unsigned(out,o.planned(self.bases,self.h,self.t,self.p,self.pt,'1'*40,int(time.time())));o.verify_output(out,self.bases,self.h,self.t,self.p,self.pt,'1'*40)
   f=next(out.iterdir());raw=f.read_bytes();f.write_bytes(raw+b' ')
   with self.assertRaises(ValueError):o.verify_output(out,self.bases,self.h,self.t,self.p,self.pt,'1'*40)
 def test_simulated_future_lock_scope(self):
  # Synthetic unit-only fixture, no actual numeric draft/pin or authorization.
  pins={n:{**v,'asset_id':i+11,'state':'uploaded'} for i,(n,v) in enumerate(o.image_plan(self.pre,self.h,self.p)['candidate_inputs'].items())}
  l={'schema':'tp819-v114-batch-final-draft-lock-v1','tag':a.TAG,'catalog_version':a.VERSION,'p038_prelock_sha256':a.PRE_SHA,'p014_option_sha256':o.OPTION_SHA,'prior_raw_combined_receipt_sha256':stage.RAW_PREDECESSOR,'draft_id':1,'reviewed_draft_initial_target':'1'*40,'candidate_asset_pins':pins}
  r={'schema':'tp819-v114-batch-root-draft-review-v1','authorization':'draft-signing-only','tag':a.TAG,'draft_id':1,'reviewed_lock_content_sha256':hashlib.sha256(stage.shared.jbytes(l)).hexdigest(),'p038_prelock_sha256':a.PRE_SHA,'p014_option_sha256':o.OPTION_SHA,'prior_raw_combined_receipt_sha256':stage.RAW_PREDECESSOR,'candidate_asset_pins':pins,'verified_candidate_assets':pins,'verified_initial_target':'1'*40,'market_receipt_id':None}
  with tempfile.TemporaryDirectory() as d:
   lf=pathlib.Path(d)/'lock.json';rf=pathlib.Path(d)/'receipt.json';lf.write_text(json.dumps(l));rf.write_text(json.dumps(r));sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
   with mock.patch.multiple(stage,LOCK=lf,ROOT_RECEIPT=rf,APPROVED_DRAFT='1',APPROVED_LOCK=sha(lf),APPROVED_RECEIPT=sha(rf)):
    self.assertEqual(stage.review('1',sha(rf)),l)
    with self.assertRaises(ValueError):stage.review('2',sha(rf))
   bad={**r,'authorization':'public-release'};rf.write_text(json.dumps(bad))
   with mock.patch.multiple(stage,LOCK=lf,ROOT_RECEIPT=rf,APPROVED_DRAFT='1',APPROVED_LOCK=sha(lf),APPROVED_RECEIPT=sha(rf)),self.assertRaises(ValueError):stage.review('1',sha(rf))
 def test_readonly_signer_no_private_draft(self):
  revision='1'*40;trust=pathlib.Path('root.pem');out=pathlib.Path('out');images=pathlib.Path('images');lock={'exact':'reviewed'}
  for phase in ('prepare','stage','verify-unsigned','verify-signed'):
   with self.subTest(phase=phase),mock.patch.object(sys,'argv',['stage',phase,'--trust-root',str(trust),'--out',str(out),'--images',str(images),'--authorized-tag',a.TAG,'--draft','1','--revision',revision,'--approved-revision',revision,'--review-receipt','reviewed']),mock.patch.multiple(stage,review=mock.DEFAULT,verify_live_candidate=mock.DEFAULT,verify_live_prior=mock.DEFAULT,live_baseline=mock.DEFAULT,old_assets=mock.DEFAULT,exact_draft=mock.DEFAULT,prepare=mock.DEFAULT,stage=mock.DEFAULT) as m,mock.patch.multiple(a,prelock=mock.DEFAULT,baselines=mock.DEFAULT) as am,mock.patch.multiple(o,option=mock.DEFAULT,verify_output=mock.DEFAULT) as om:
    m['review'].return_value=lock;am['prelock'].return_value=(self.pre,self.h,self.t);am['baselines'].return_value=self.bases;om['option'].return_value=(self.opt,self.p,self.pt)
    if phase.startswith('verify-'):m['exact_draft'].side_effect=AssertionError('private draft hidden from read-only signer')
    stage.main();m['verify_live_candidate'].assert_called_once_with(self.h,self.opt);m['verify_live_prior'].assert_called_once_with(self.pre);m['live_baseline'].assert_called_once_with(self.pre,trust);m['old_assets'].assert_called_once_with(self.pre)
    if phase.startswith('verify-'):m['exact_draft'].assert_not_called();om['verify_output'].assert_called_once_with(out,self.bases,self.h,self.t,self.p,self.pt,revision,trust if phase=='verify-signed' else None)
    else:m['exact_draft'].assert_called_once_with('1',revision);m[phase].assert_called_once_with(self.pre,self.bases,self.h,self.t,self.p,self.pt,lock,'1',revision,images,out,trust)
if __name__=='__main__':unittest.main()
