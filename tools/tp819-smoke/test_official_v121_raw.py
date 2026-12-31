"""Pure local guard tests only. Mocked metadata is not public evidence."""
import copy,json,unittest
from unittest.mock import patch
import official_v121_raw as m
class Gates(unittest.TestCase):
 def held(self):
  x=m.pins(require_live=False);x['state']='HOLD_DEFAULT'
  for k in m.PUBLIC_FIELDS:
   if k!='installer_main_commit_at_freeze':x[k]=None
  return x
 def check(self,x,require_live=True):
  with patch.object(m,'PIN') as pin:
   pin.read_text.return_value=json.dumps(x)
   return m.pins(require_live=require_live)
 def test_actual_hold(self):
  with self.assertRaises(AssertionError):self.check(self.held())
  x=self.held();assert all(x[k] is None for k in m.PUBLIC_FIELDS if k!='installer_main_commit_at_freeze')
  with self.assertRaises(AssertionError):self.check(dict(x,state='PUBLIC_DEFAULT_VERIFIED'))
 def test_pending_non_null_not_accepted_as_hold(self):
  x=self.held();x['public_release_id']=504965385
  with self.assertRaises(AssertionError):self.check(x,False)
 def mock_live(self):
  # In-memory synthetic structural positive case only, never saved to pins.
  # Release metadata is actual locked proof; only default activation fields below are mocked.
  x=self.held();x.update(x['verified_public_release_fields']);x.update(state='PUBLIC_DEFAULT_VERIFIED',public_live_files_sha256=m.STAGED_SHA,default_pages_commit='b'*40,installer_main_commit_at_freeze='c'*40)
  return x
 def test_live_gate_all_fields(self):
  x=self.mock_live();self.check(x)
  for key in m.PUBLIC_FIELDS:
   with self.subTest(key=key):
    bad=copy.deepcopy(x);bad[key]=None
    with self.assertRaises((AssertionError,TypeError)):self.check(bad)
 def test_bad_readback(self):
  for key,value in [('public_release_id',1),('public_release_target_commit','0'*40),('public_release_published_at','2000-01-01T00:00:00'),('public_release_asset_count',209),('public_catalog_asset_ids',{}),('public_original_archive_asset_ids',{'amd64':1,'arm64':2}),('public_agent_asset_ids',{'amd64':200,'arm64':200}),('public_live_files_sha256',{}),('public_readback_sha256','null'),('default_pages_commit','x'),('installer_main_commit_at_freeze','x')]:
   with self.subTest(key=key):
    x=self.mock_live();x[key]=value
    with self.assertRaises((AssertionError,ValueError,TypeError)):self.check(x)
 def test_staged_identity_cannot_mutate(self):
  for field in ('staged_signed_files_sha256','variants','architectures'):
   x=self.held()
   if field=='staged_signed_files_sha256':x[field]['catalog-linux-amd64.json']='f'*64
   elif field=='variants':x[field]['amd64-classic']['exact_signed_entry']['env_user']['ENERGY_DATA_ALLOWED_CIDRS']['default']='0.0.0.0/0'
   else:x[field]['amd64']['app_sha256']='b'*64
   with self.assertRaises(AssertionError):self.check(x,False)
 def test_public_release_and_index_lock(self):
  for key,value in [('candidate_index','sha256:'+'f'*64),('verified_public_release_fields',{})]:
   x=self.held();x[key]=value
   with self.assertRaises(AssertionError):self.check(x,False)
  x=self.mock_live();x['public_catalog_asset_ids']={k:100+i for i,k in enumerate(m.STAGED_SHA)}
  with self.assertRaises(AssertionError):self.check(x)
 def test_exact_current_runtime_store(self):
  for raw,variant in ((b'"overlay2"\n[["Backing Filesystem","extfs"]]','classic'),(b'"overlayfs"\n[["driver-type","io.containerd.snapshotter.v1"]]','containerd')):
   with patch.object(m,'run',return_value=raw):self.assertEqual(m.store(),variant)
  with patch.object(m,'run',return_value=b'"overlayfs"\n[["driver-type","unknown"]]'):
   with self.assertRaises(AssertionError):m.store()
 def test_absence_both_variants(self):
  p=self.held();ids=[m.variant_entry(p,a)['image_id'] for a in ('classic','containerd')]
  class R:
   def __init__(self,rc,msg):self.returncode=rc;self.stderr=msg
  with patch.object(m.subprocess,'run',side_effect=[R(1,'No such image: '+ids[0]),R(1,'No such image: '+ids[1])]) as run:
   m.clean(p);self.assertEqual(run.call_count,2)
  with patch.object(m.subprocess,'run',side_effect=[R(1,'No such image: '+ids[0]),R(0,'')]):
   with self.assertRaises(AssertionError):m.clean(p)
 def test_wrong_agent_network_does_not_touch_firewall(self):
  n={'Name':'tp819-ci-1-1_thingspanel_network','EnableIPv6':False,'IPAM':{'Config':[{'Subnet':m.SUBNET}]}}
  with patch.object(m,'inspect',side_effect=[n,{'NetworkSettings':{'Networks':{'wrong':{}}},'State':{'Running':True}}]),patch.object(m,'run') as run:
   with self.assertRaises(AssertionError):m.firewall('tp819-ci-1-1','add')
   run.assert_not_called()
 def test_source_boundary(self):
  p=self.mock_live();m.source_boundary(p['installer_main_commit_at_freeze'],m.TEST_PATHS,p)
  with self.assertRaises(AssertionError):m.source_boundary('f'*40,m.TEST_PATHS,p)
  with self.assertRaises(AssertionError):m.source_boundary(p['installer_main_commit_at_freeze'],m.TEST_PATHS|{'runtime.go'},p)
 def test_static_workflow(self):
  text=(m.ROOT/'.github/workflows/tp819-v104-p001-official-smoke.yml').read_text()
  self.assertIn(m.REF,text);self.assertIn('permissions:\n  contents: read',text)
  self.assertIn('workflow_dispatch:',text);self.assertNotIn('push:',text);self.assertNotIn('pull_request:',text)
  self.assertIn('task: P014',text);self.assertIn('id: energy-data',text)
  self.assertIn('fetch-depth: 2',text);self.assertIn('check-pins',text)
if __name__=='__main__':unittest.main()
