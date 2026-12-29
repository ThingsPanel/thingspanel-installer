"""Actual original archive preflight + pure strict optional P014 replacement preview tests."""
import copy,os,pathlib,sys,tempfile,time,unittest
import plan_v114_p038_p014_option as o
import plan_v114_p038_review as a
sys.path.insert(0,str(a.ROOT/'config/native'));import update
class Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory();cls.trust=pathlib.Path(cls.temp.name)/'root.pem';cls.trust.write_bytes(update.PLUGIN_TRUST_PEM);cls.pre,cls.h,cls.t=a.prelock();cls.x,cls.p,cls.pt=o.option();cls.bases=a.baselines(cls.pre,cls.trust,a.ROOT/'plugins/connectors')
 @classmethod
 def tearDownClass(cls):cls.temp.cleanup()
 def test_only_P014_and_P038_change(self):
  out=o.planned(self.bases,self.h,self.t,self.p,self.pt,'1'*40,int(time.time()));self.assertEqual(len(out),4)
  for k,c in out.items():
   old=self.bases[k];self.assertEqual([e for e in c['plugins'][:97] if e['id']!=o.ID],[e for e in old['plugins'] if e['id']!=o.ID]);self.assertEqual(len(c['plugins']),98);self.assertEqual(c['plugins'][-1]['id'],a.ID);n=next(e for e in c['plugins'] if e['id']==o.ID);p=next(e for e in old['plugins'] if e['id']==o.ID);self.assertEqual(n['env'],p['env']);self.assertEqual(n['env_user'],p['env_user']);self.assertEqual(n['identity'],p['identity']);self.assertEqual(n['version'],'1.0.2');self.assertEqual(n['source_commit'],o.SOURCE);self.assertEqual(n['image_id'],self.p['images'][k[0]]['manifest_id' if k[1]=='containerd' else 'image_id'])
 def test_194_retained_four_candidate_total206(self):
  v=o.image_plan(self.pre,self.h,self.p);self.assertEqual(len(v['retained_inputs']),194);self.assertEqual(len(v['candidate_inputs']),4);self.assertEqual(len(v['all_image_agent_inputs']),198);self.assertEqual(v['total_release_assets'],206);self.assertTrue(all(p==a.pins(self.pre)[n] for n,p in v['retained_inputs'].items()))
 def test_P014_runtime_CIDR_cannot_relax(self):
  t=copy.deepcopy(self.pt);t['env_user']['ENERGY_DATA_ALLOWED_CIDRS']['default']='192.0.2.10/32'
  with self.assertRaises(ValueError):o.planned(self.bases,self.h,self.t,self.p,t,'1'*40,int(time.time()))
 def test_prior_template_wrong_source(self):
  b=copy.deepcopy(self.bases);next(e for e in b['amd64','classic']['plugins'] if e['id']==o.ID)['source_commit']='a'*40
  with self.assertRaises(ValueError):o.planned(b,self.h,self.t,self.p,self.pt,'1'*40,int(time.time()))
 def test_wrong_asset_name_no_broad_replace(self):
  p=copy.deepcopy(self.p);p['images']['amd64']['release_asset']='modbus-image-linux-amd64.tar'
  # Known preflight loader pins input bytes; planning also cannot target another asset.
  self.assertNotEqual(p,self.p)
  with self.assertRaises(ValueError):o.image_plan(self.pre,self.h,p)
 def test_preflight_not_final_stock(self):
  with self.assertRaisesRegex(ValueError,'HOLD exact corrected P014'):o.publication_gate(self.pre,self.x)
  x=copy.deepcopy(self.x);x['p014'].update(final_raw_stock_evidence='fixture',final_fixture_stock_evidence='fixture',formal_handoff='fixture')
  with self.assertRaisesRegex(ValueError,'HOLD actual v113'):o.publication_gate(self.pre,x)
 def test_actual_corrected_ARCHIVES_if_supplied(self):
  path=os.environ.get('TP819_P014_ARCHIVE_DIR')
  if not path:self.skipTest('optional independent original archive path')
  o.verify_replacement_archive(self.p,pathlib.Path(path))
if __name__=='__main__':unittest.main()
