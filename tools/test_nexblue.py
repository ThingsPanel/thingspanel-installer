"""Offline regressions for draft-only scope; no vendor or GitHub access."""
import copy, tempfile, unittest
from pathlib import Path
import plan_nexblue as plan
import stage_nexblue as stage
class NexBluePlanTest(unittest.TestCase):
 def setUp(self):
  self.x=plan.lock();self.b={n:plan.load(plan.PACK/n) for n in self.x['baseline_catalogs']}
  self.now=max(b['published_at'] for b in self.b.values())+1
 def test_hold_fails_closed(self):
  import json
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'hold.json';x=copy.deepcopy(self.x);x.update(status='HOLD_NOT_AUTHORIZED',tag=None,draft=None);p.write_text(json.dumps(x))
   with patch.object(plan,'LOCK',p):
    with self.assertRaises(ValueError):plan.lock()
 def test_append_all_variants(self):
  prior=copy.deepcopy(self.b);result=plan.planned(self.x,self.b,'a'*40,self.now);self.assertEqual(self.b,prior)
  for n,d in result.items():
   self.assertEqual(d['plugins'][:-1],prior[n]['plugins']);self.assertEqual(len(d['plugins']),100);self.assertEqual(d['agent_sha256'],prior[n]['agent_sha256']);self.assertEqual(d['expires_at'],prior[n]['expires_at'])
   e=d['plugins'][-1];self.assertEqual(e['id'],'nexblue-cloud');self.assertEqual(e['source_commit'],plan.SOURCE);self.assertEqual(e['installer_commit'],'a'*40)
   pin=self.x['candidate']['images']['arm64' if 'arm64' in n else 'amd64'];self.assertEqual(e['image_id'],pin['manifest_id' if '-containerd' in n else 'image_id']);self.assertEqual(e['image_archive_sha256'],pin['image_archive_sha256'])
 def test_duplicate_service_or_id(self):
  for field in ('id','service_identifier','network_alias'):
   with self.subTest(field=field):
    b=copy.deepcopy(self.b);row=next(iter(b.values()))['plugins'][0]
    if field=='id':row['id']='nexblue-cloud'
    else:row['platform'][field]='nexblue-cloud'
    with self.assertRaises(ValueError):plan.planned(self.x,b,'a'*40,self.now)
 def test_wrong_time_or_revision(self):
  with self.assertRaises(ValueError):plan.planned(self.x,self.b,'x'*40,self.now)
  with self.assertRaises(ValueError):plan.planned(self.x,self.b,'a'*40,self.now-1)
 def test_asset_scope(self):
  pins=stage.expected_binary(self.x);self.assertEqual(len(pins),202)
  for n,v in self.x['previous_release']['assets'].items():
   if n.endswith('.tar') or n.startswith('tp-agent-linux-'):self.assertEqual(pins[n],v)
  self.assertEqual(set(stage.candidate_pins(self.x)),{'nexblue-cloud-image-linux-amd64.tar','nexblue-cloud-image-linux-arm64.tar'})
  z=copy.deepcopy(self.x);z['candidate']['images']['amd64']['release_asset']='dali2-image-linux-amd64.tar'
  self.assertRaises(ValueError,stage.expected_binary,z)
 def test_wrong_unsigned_output_rejected(self):
  import json
  with tempfile.TemporaryDirectory() as td:
   out=Path(td)
   for n,d in plan.planned(self.x,self.b,'a'*40,self.now).items():(out/n).write_text(json.dumps(d))
   stage.verify_out(self.x,self.b,out,'a'*40)
   p=next(out.glob('*.json'));d=json.loads(p.read_text());d['plugins'][1]['version']='bad';p.write_text(json.dumps(d))
   with self.assertRaises(ValueError):stage.verify_out(self.x,self.b,out,'a'*40)
if __name__=='__main__':unittest.main()
