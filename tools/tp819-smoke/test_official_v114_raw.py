import json,pathlib,unittest
from unittest.mock import patch
import official_v114_raw as m
class Gates(unittest.TestCase):
 def test_hold(self):
  with patch.object(m,'PIN') as pin:
   pin.read_text.return_value='{"state":"HOLD"}'
   with self.assertRaises(AssertionError):m.pins()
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
  with patch.object(m.subprocess,'run',return_value=R()):
   with self.assertRaises(AssertionError):m.clean({'expected_products':{'x':{'image_id':'sha256:x'}}})
if __name__=='__main__':unittest.main()
