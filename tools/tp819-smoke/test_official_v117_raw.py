import copy,json,pathlib,unittest
from unittest.mock import patch
import official_v117_raw as m
class Gates(unittest.TestCase):
 def test_hold(self):
  held=m.pins(require_live=False);held.update(state='HOLD_DEFAULT',default_pages_commit=None)
  with patch.object(m,'PIN') as pin:
   pin.read_text.return_value=json.dumps(held)
   with self.assertRaises(AssertionError):m.pins()
 def test_fabricated_live_without_signer_rejected(self):
  x=m.pins(require_live=False)
  x.update(state='PUBLIC_DEFAULT_VERIFIED',default_pages_commit='a'*40,signer_commit=None)
  with patch.object(m,'PIN') as pin:
   pin.read_text.return_value=json.dumps(x)
   with self.assertRaises((AssertionError,TypeError)):m.pins()
 def test_candidate_secret_field_policy(self):
  for k in ('NEXBLUE_OWNER_SERIAL_SECRET','NEXBLUE_OWNER_USERNAME_SECRET','NEXBLUE_OWNER_REFERENCE_SECRET'):
   x=m.pins(require_live=False);x['variants']['classic']['candidate_entry']['env_user'][k]['secret']=False
   with patch.object(m,'PIN') as pin:
    pin.read_text.return_value=json.dumps(x)
    with self.assertRaises(AssertionError):m.pins(require_live=False)
 def test_known_store(self):
  for raw,v in ((b'"overlay2"\n[["Backing Filesystem","extfs"]]', 'classic'),(b'"overlayfs"\n[["driver-type","io.containerd.snapshotter.v1"]]', 'containerd')):
   with patch.object(m,'run',return_value=raw):self.assertEqual(m.store(),v)
 def test_unknown_store(self):
  with patch.object(m,'run',return_value=b'"overlayfs"\n[["driver-type","unknown"]]'):
   with self.assertRaises(AssertionError):m.store()
 def test_exact_entry_not_mutable(self):
  x=m.pins(require_live=False)
  x['variants']['classic']['candidate_entry']['env_user']['NEXBLUE_OWNER_PASSWORD']['default']='bad'
  with patch.object(m,'PIN') as pin:
   pin.read_text.return_value=json.dumps(x)
   with self.assertRaises(AssertionError):m.pins(require_live=False)
 def test_agent_network_guard(self):
  n={'Name':'tp819-ci-1-1_thingspanel_network','EnableIPv6':False,'IPAM':{'Config':[{'Subnet':m.SUBNET}]}}
  with patch.object(m,'inspect',side_effect=[n,{'NetworkSettings':{'Networks':{'wrong':{}}},'State':{'Running':True}}]),patch.object(m,'run') as run:
   with self.assertRaises(AssertionError):m.firewall('tp819-ci-1-1','add')
   run.assert_not_called()
 def test_network_ipv6_guard(self):
  with patch.object(m,'inspect',return_value={'Name':'tp819-ci-1-1_thingspanel_network','EnableIPv6':True}):
   with self.assertRaises(AssertionError):m.firewall('tp819-ci-1-1','add')
 def test_image_absence_not_transport_error(self):
  class R:returncode=1;stderr='daemon unavailable'
  with patch.object(m,'store',return_value='classic'),patch.object(m.subprocess,'run',return_value=R()):
   with self.assertRaises(AssertionError):m.clean(m.pins(require_live=False))
if __name__=='__main__':unittest.main()
