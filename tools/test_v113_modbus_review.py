"""Ordinary offline tests: actual signed v112 baseline and exact reviewed candidate receipts.
Optional locally available immutable archive checks; never sign/download or publish.
"""
import copy,hashlib,json,os,pathlib,shutil,sys,tempfile,time,unittest
from unittest import mock
import plan_v113_modbus as p
import stage_v113_modbus_draft as stage
sys.path.insert(0,str(p.ROOT/'config/native'));import update
class Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory();cls.trust=pathlib.Path(cls.temp.name)/'root.pem';cls.trust.write_bytes(update.PLUGIN_TRUST_PEM);cls.pre,cls.h=p.prelock();cls.bases=p.baselines(cls.pre,cls.trust,base_dir=p.ROOT/'tools/testdata/tp819-v112/plugins/connectors')
 @classmethod
 def tearDownClass(cls):cls.temp.cleanup()
 def test_actual_v113_default_exact_transform(self):
  p.verify_output(p.ROOT/'tools/testdata/tp819-v113/plugins/connectors',self.bases,self.h,'037dc1d01694783576a6572280736a0bc8cf1de0',self.trust)
 def test_exact_signed_public_baseline(self):self.assertEqual(len(self.bases),4);self.assertEqual(len(p.pins(self.pre)),204)
 def test_pure_exact_only_replacement(self):
  x=p.planned(self.bases,self.h,'1'*40,int(time.time()));self.assertEqual(len(x),4)
  for (a,s),new in x.items():
   old=self.bases[a,s];self.assertEqual(len(new['plugins']),97)
   self.assertEqual([e for e in new['plugins'] if e['id']!='modbus'],[e for e in old['plugins'] if e['id']!='modbus'])
   e=next(e for e in new['plugins'] if e['id']=='modbus');o=next(e for e in old['plugins'] if e['id']=='modbus');self.assertTrue({k for k in set(e)|set(o) if e.get(k)!=o.get(k)}<=p.ALLOW)
   self.assertEqual(e['image_id'],self.h['architectures'][a]['manifest_id' if s=='containerd' else 'image_id']);self.assertEqual(e['source_commit'],p.SOURCE)
   self.assertEqual(new['release_tag'],p.TAG);self.assertEqual(new['version'],p.VERSION)
 def test_exact_retention_inventory(self):
  r=p.retained(self.pre,self.h);c=p.chosen(self.h);self.assertEqual(len(r),194);self.assertEqual(set(c),{'modbus-image-linux-amd64.tar','modbus-image-linux-arm64.tar'});self.assertEqual(len(p.image_inputs(self.pre,self.h)),196);self.assertTrue(set(c).isdisjoint(r));self.assertTrue(all(v==p.pins(self.pre)[n] for n,v in r.items()))
 def test_prior_source_drift_rejected(self):
  b=copy.deepcopy(self.bases);next(e for e in b['amd64','classic']['plugins'] if e['id']=='modbus')['source_commit']='a'*40
  with self.assertRaises(ValueError):p.planned(b,self.h,'1'*40,int(time.time()))
 def test_bad_revision_rejected(self):
  with self.assertRaises(ValueError):p.planned(self.bases,self.h,'wrong',int(time.time()))
 def test_missing_previous_asset_rejected(self):
  b=copy.deepcopy(self.pre);b['baseline']['all_prior_asset_pins'].pop('tp-agent-linux-amd64')
  with self.assertRaises(ValueError):p.retained(b,self.h)
 def test_missing_candidate_arch_rejected(self):
  h=copy.deepcopy(self.h);h['architectures'].pop('arm64')
  with self.assertRaises(ValueError):p.retained(self.pre,h)
 def test_stock_bad_or_incomplete_rejected(self):
  lines=set((p.PACK/'v113-modbus-stock-acceptance.txt').read_text().splitlines());p.validate_stock(lines)
  for bad in ['PASS RTU-valid-coil matched-ack-and-independent-poll','PASS TCP-bad-ack-empty invalid-ack-no-false-telemetry','PASS TCP-no-wire-overflow zero-wire-not-point-authorization','PASS RTU bad-crc-invalid-no-current-or-history']:
   with self.subTest(bad=bad),self.assertRaises(ValueError):p.validate_stock(lines-{bad})
  with self.assertRaises(ValueError):p.validate_stock(lines|{'FAIL_GATE test'})
 def test_stage_fail_closed(self):
  with mock.patch.object(stage,'APPROVED_DRAFT',None),self.assertRaisesRegex(ValueError,'HOLD'):stage.review('1','arbitrary')
  with self.assertRaises(ValueError):stage.review('1','arbitrary')
 def test_actual_independent_draft_lock(self):
  l=stage.review('501755422','3643636690bc9fab4fc360868140b9987bd2939f41e0e40fb7350eff25658cb0');self.assertEqual(l['draft_id'],501755422);self.assertEqual({k:v['asset_id'] for k,v in l['candidate_asset_pins'].items()},{'modbus-image-linux-amd64.tar':962223226,'modbus-image-linux-arm64.tar':962227130})
 def test_predecessor_actual_raw_both(self):
  raw=self.pre['baseline']['previous_raw_stock_gates'];self.assertEqual(raw['run'],52430215806);self.assertEqual(raw['combined_receipt_sha256'],stage.PREDECESSOR_RAW_RECEIPT)
  with mock.patch.object(stage,'PREDECESSOR_RAW_RECEIPT',None),self.assertRaisesRegex(ValueError,'HOLD'):stage.review('1','x')
 def test_synthetic_future_lock_and_root_receipt_gate(self):
  # Deliberate isolated unit fixture only: no actual draft ID or signing authority claimed.
  pins={n:{**v,'asset_id':i+11,'state':'uploaded'} for i,(n,v) in enumerate(p.chosen(self.h).items())}
  l={'schema':'tp819-v113-modbus-final-draft-lock-v1','tag':p.TAG,'catalog_version':p.VERSION,'prelock_sha256':p.PRE_SHA,'prior_raw_combined_receipt_sha256':stage.PREDECESSOR_RAW_RECEIPT,'draft_id':1,'reviewed_draft_initial_target':'1'*40,'candidate_asset_pins':pins}
  r={'schema':'tp819-v113-modbus-root-draft-review-v1','authorization':'draft-signing-only','tag':p.TAG,'draft_id':1,'reviewed_lock_content_sha256':hashlib.sha256(stage.shared.jbytes(l)).hexdigest(),'prelock_sha256':p.PRE_SHA,'prior_raw_combined_receipt_sha256':stage.PREDECESSOR_RAW_RECEIPT,'candidate_asset_pins':pins,'verified_candidate_assets':pins,'verified_initial_target':'1'*40,'market_receipt_id':None}
  with tempfile.TemporaryDirectory() as t:
   lf=pathlib.Path(t)/'fixture-lock.json';rf=pathlib.Path(t)/'fixture-root.json';lf.write_text(json.dumps(l));rf.write_text(json.dumps(r));d=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
   with mock.patch.multiple(stage,LOCK=lf,ROOT_RECEIPT=rf,APPROVED_DRAFT='1',APPROVED_LOCK=d(lf),APPROVED_RECEIPT=d(rf)):
    self.assertEqual(stage.review('1',d(rf)),l)
    with self.assertRaises(ValueError):stage.review('2',d(rf))
    with self.assertRaises(ValueError):stage.review('1','unapproved')
   bad={**r,'authorization':'public-release'};rf.write_text(json.dumps(bad))
   with mock.patch.multiple(stage,LOCK=lf,ROOT_RECEIPT=rf,APPROVED_DRAFT='1',APPROVED_LOCK=d(lf),APPROVED_RECEIPT=d(rf)),self.assertRaises(ValueError):stage.review('1',d(rf))
 def test_private_draft_checks_scoped_away_from_readonly_signer(self):
  # The sign job's read-only token cannot enumerate private draft releases; no
  # permission escalation. Sign modes still require all shared verification and
  # exact unsigned/signed output; prepare/stage continue private draft validation.
  revision='1'*40;trust=pathlib.Path('root.pem');out=pathlib.Path('out');images=pathlib.Path('images');lock={'exact':'reviewed'}
  for phase in ('prepare','stage','verify-unsigned','verify-signed'):
   with self.subTest(phase=phase),mock.patch.object(sys,'argv',['stage',phase,'--trust-root',str(trust),'--out',str(out),'--images',str(images),'--authorized-tag',p.TAG,'--draft','501755422','--revision',revision,'--approved-revision',revision,'--review-receipt',stage.APPROVED_RECEIPT]),mock.patch.multiple(stage,review=mock.DEFAULT,verify_live_candidate=mock.DEFAULT,verify_live_prior=mock.DEFAULT,live_baseline=mock.DEFAULT,old_assets=mock.DEFAULT,exact_draft=mock.DEFAULT,prepare=mock.DEFAULT,stage=mock.DEFAULT) as m,mock.patch.multiple(p,prelock=mock.DEFAULT,baselines=mock.DEFAULT,verify_output=mock.DEFAULT) as pm:
    m['review'].return_value=lock;pm['prelock'].return_value=(self.pre,self.h);pm['baselines'].return_value=self.bases
    if phase.startswith('verify-'):m['exact_draft'].side_effect=AssertionError('private draft is not visible to readonly signer')
    stage.main()
    m['review'].assert_called_once_with('501755422',stage.APPROVED_RECEIPT);m['verify_live_candidate'].assert_called_once_with(self.h);m['verify_live_prior'].assert_called_once_with(self.pre);m['live_baseline'].assert_called_once_with(self.pre,trust);m['old_assets'].assert_called_once_with(self.pre)
    if phase.startswith('verify-'):
     m['exact_draft'].assert_not_called();m['prepare'].assert_not_called();m['stage'].assert_not_called();pm['verify_output'].assert_called_once_with(out,self.bases,self.h,revision,trust if phase=='verify-signed' else None)
    else:
     m['exact_draft'].assert_called_once_with('501755422',revision);m[phase].assert_called_once_with(self.pre,self.bases,self.h,lock,'501755422',revision,images,out,trust);pm['verify_output'].assert_not_called()
 def test_candidate_ids_reject_missing_conflicting(self):
  x={n:{**v,'asset_id':i+1,'state':'uploaded'} for i,(n,v) in enumerate(p.chosen(self.h).items())};remote={n:{'id':v['asset_id'],'digest':'sha256:'+v['sha256'],'size':v['size'],'state':'uploaded'} for n,v in x.items()};stage.candidate_ids(remote,x)
  bad=copy.deepcopy(remote);bad[next(iter(bad))]['id']=9
  with self.assertRaises(ValueError):stage.candidate_ids(bad,x)
 def test_original_exact_archives_if_supplied(self):
  path=os.environ.get('TP819_V113_LOCAL_ARCHIVES')
  if path is None:self.skipTest('optional actual immutable archive files for independent local proof; pure signed-base tests always run')
  with tempfile.TemporaryDirectory() as tmp:
   for a in p.ARCHES:shutil.copyfile(pathlib.Path(path)/a/f'modbus-image-linux-{a}.tar',pathlib.Path(tmp)/f'modbus-image-linux-{a}.tar')
   p.verify_candidate(self.h,pathlib.Path(tmp))
if __name__=='__main__':unittest.main()
