"""Local unit tests only: generated gate inputs remain in memory, never signed evidence."""
import copy,json,subprocess,unittest
from unittest.mock import patch
import official_v112_p011 as h
import official_v112_p041 as peer
import prepare_v112_p011 as prep

class Gates(unittest.TestCase):
 def good(self):
  own=json.loads(h.PACKAGE_PATH.read_text())['template'];other=peer.archive_handoff()['template']
  def entry(t,id,source,image,archive,size):
   e=copy.deepcopy(t);e.update(id=id,source_commit=source,installer_commit='a'*40,image_platform='linux/amd64',image_id=image,image_archive_sha256=archive,image_archive_size=size);return e
  return dict(state='PUBLIC_DEFAULT_VERIFIED',release_tag=h.RELEASE,version=h.VERSION,agent_sha256=h.AGENT_SHA,catalog_sha256='b'*64,sig_sha256='c'*64,retained_entries_sha256='d'*64,default_pages_commit='e'*40,public_release_id=1,entries={h.ID:entry(own,h.ID,h.SOURCE,h.IMAGE,h.ARCHIVE_SHA,h.ARCHIVE_SIZE),h.OTHER:entry(other,h.OTHER,h.OTHER_SOURCE,h.OTHER_IMAGE,h.OTHER_ARCHIVE_SHA,h.OTHER_ARCHIVE_SIZE)})
 def test_hold_and_required_pins(self):
  with self.assertRaises(AssertionError):h.pinned(json.loads(h.PIN_PATH.read_text()))
  for field in ('catalog_sha256','sig_sha256','retained_entries_sha256','default_pages_commit'):
   x=self.good();x[field]='0'*len(x[field])
   with self.assertRaises(AssertionError):h.pinned(x)
  for v in (0,None,True):
   x=self.good();x['public_release_id']=v
   with self.assertRaises(AssertionError):h.pinned(x)
 def test_exact_two_entries(self):
  x=self.good();self.assertEqual(h.pinned(x),x);self.assertEqual(peer.pinned(x),x)
  for target in (h.ID,h.OTHER):
   for field,bad in [('source_commit','0'*40),('image_id','sha256:'+'0'*64),('image_archive_size',1),('delivery','preload'),('env',[])]:
    x=self.good();x['entries'][target][field]=bad
    with self.assertRaises(AssertionError):h.pinned(x)
  x=self.good();x['entries'][h.ID]['env_user']['RSCP_ALLOWED_CIDRS']['default']='0.0.0.0/0'
  with self.assertRaises(AssertionError):h.pinned(x)
  x=self.good();x['entries'][h.ID]['description']='unreviewed copy'
  with self.assertRaises(AssertionError):h.pinned(x)
 def test_dual_absence(self):
  def result(text,rc=1):return subprocess.CompletedProcess([],rc,'',text)
  with patch.object(h.subprocess,'check_output',return_value=b'[]'),patch.object(h.subprocess,'run',side_effect=[result('No such image: '+h.IMAGE),result('No such image: '+h.OTHER_IMAGE)]):h.clean()
  with patch.object(h.subprocess,'check_output',return_value=b'[]'),patch.object(h.subprocess,'run',side_effect=[result('No such image: '+h.IMAGE),result('daemon unavailable')]):
   with self.assertRaises(AssertionError):h.clean()
 def test_exact_prior_fixture_and_receipt(self):
  x=json.loads(h.PACKAGE_PATH.read_text());self.assertEqual(h.sha(h.PACKAGE_PATH),h.PACKAGE_SHA);self.assertEqual(len(x['architectures']['amd64']['licenses']),17)
  for name in ('cmd/labsim/main.go','ci/v1410/fixture_audit.py','ci/v1410/negative_discovery.py','ci/v1410/readback.py'):self.assertIn(name,prep.PINS)
if __name__=='__main__':unittest.main()
