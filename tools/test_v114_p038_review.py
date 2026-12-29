"""Local-only actual public baseline preview; no synthetic release authorization."""
import copy,json,os,pathlib,sys,tempfile,time,unittest
import plan_v114_p038_review as p
sys.path.insert(0,str(p.ROOT/'config/native'));import update
class Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory();cls.trust=pathlib.Path(cls.temp.name)/'root.pem';cls.trust.write_bytes(update.PLUGIN_TRUST_PEM);cls.pre,cls.h,cls.template=p.prelock()
  # Local pre-activation preview uses exact saved anonymous public signed bytes.
  # Normal CI after actual activation uses the repository signed catalog; no skip.
  base=p.ROOT/'plugins/connectors';tag=json.loads((base/'catalog-linux-amd64.json').read_text())['release_tag'];base=base if tag==p.OLD else p.ROOT.parent/'public-v113';cls.bases=p.baselines(cls.pre,cls.trust,base)
 @classmethod
 def tearDownClass(cls):cls.temp.cleanup()
 def test_actual_signed_public_v113(self):self.assertEqual(len(self.bases),4);self.assertEqual(len(p.pins(self.pre)),204)
 def test_exact_additive_only(self):
  x=p.planned(self.bases,self.h,self.template,'1'*40,int(time.time()));self.assertEqual(len(x),4)
  for (a,s),c in x.items():
   self.assertEqual(c['plugins'][:97],self.bases[a,s]['plugins']);self.assertEqual(len(c['plugins']),98);e=c['plugins'][-1];self.assertEqual(e['id'],p.ID);self.assertEqual(e['version'],'0.1.0');self.assertEqual(e['env_user'],self.template['env_user']);self.assertEqual(e['env'],self.template['env']);self.assertEqual(e['image_id'],self.h['images'][a]['manifest_id' if s=='containerd' else 'image_id']);self.assertEqual(e['source_commit'],p.SOURCE);self.assertEqual(c['release_tag'],p.TAG);self.assertEqual(c['version'],p.VERSION)
 def test_exact_retained_196(self):
  a=p.image_inputs(self.pre,self.h);new=p.chosen(self.h);self.assertEqual(len(a),198);self.assertEqual(len(new),2);self.assertTrue(all(v==p.pins(self.pre)[n] for n,v in a.items() if n not in new))
 def test_owner_scope_cannot_relax(self):
  t=copy.deepcopy(self.template);t['env_user']['PLEOS_PRIVATE_PROTOTYPE']['pattern']='any'
  with self.assertRaises(ValueError):p.validate_template(t)
  t=copy.deepcopy(self.template);t['env_user']['PLEOS_OWNER_CLIENT_SECRET']['secret']=False
  with self.assertRaises(ValueError):p.validate_template(t)
  t=copy.deepcopy(self.template);t['env_user']['PLEOS_OWNER_BRAND']['default']='kia'
  with self.assertRaises(ValueError):p.validate_template(t)
 def test_wrong_source_template(self):
  t=copy.deepcopy(self.template);t['description']='other scope'
  with self.assertRaises(ValueError):p.planned(self.bases,self.h,t,'1'*40,int(time.time()))
 def test_optional_P014_fail_closed(self):
  with self.assertRaisesRegex(ValueError,'HOLD P014'):p.image_inputs(self.pre,self.h,{'id':'energy-data','version':'1.0.2'})
  with self.assertRaisesRegex(ValueError,'HOLD P014'):p.planned(self.bases,self.h,self.template,'1'*40,int(time.time()),{'id':'energy-data'})
 def test_signing_gate_hold(self):
  with self.assertRaisesRegex(ValueError,'HOLD actual v113'):p.publication_gate(self.pre)
  x=copy.deepcopy(self.pre);x['baseline'].update(default_activation_receipt='fixture',raw_default_stock_receipt='fixture')
  with self.assertRaisesRegex(ValueError,'HOLD no final'):p.publication_gate(x)
 def test_bad_raw_stock_and_fixture_regression(self):
  with self.assertRaises(ValueError):p.validate_stock('PASS untested',[p.RAW_MARK])
  with self.assertRaises(ValueError):p.validate_stock('\n'.join(p.FIXTURE_MARKS+['FAIL stock']),p.FIXTURE_MARKS)
 def test_missing_archive(self):
  h=copy.deepcopy(self.h);h['images'].pop('arm64')
  with self.assertRaises(ValueError):p.image_inputs(self.pre,h)
 def test_actual_original_archive_bytes(self):
  path=os.environ.get('TP819_P038_ARCHIVE_DIR')
  if not path:self.skipTest('optional independent archive path; pure baseline tests run separately')
  p.verify_candidate(self.h,pathlib.Path(path))
if __name__=='__main__':unittest.main()
