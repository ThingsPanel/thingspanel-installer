import copy,json,unittest
from pathlib import Path
import plan_dali2_v115 as p
class DaliPlanTest(unittest.TestCase):
 def setUp(self):
  self.x=p.lock();self.b={n:json.loads((p.PACK/n).read_text()) for n in self.x['baseline_catalogs']}
 def test_exact_one_replacement_all_arch_stores(self):
  old=copy.deepcopy(self.b);out=p.planned(self.x,self.b,'a'*40,1800000000);self.assertEqual(old,self.b)
  for n,d in out.items():
   self.assertEqual(len(d['plugins']),98);self.assertEqual([a['id'] for a,b in zip(d['plugins'],old[n]['plugins']) if a!=b],['dali2']);self.assertEqual(d['agent_sha256'],old[n]['agent_sha256']);e=next(z for z in d['plugins'] if z['id']=='dali2');o=next(z for z in old[n]['plugins'] if z['id']=='dali2')
   for k in ['env','identity','args','health','entrypoint','kind']:self.assertEqual(e[k],o[k])
   self.assertNotIn('volumes',e);self.assertNotIn('env_user',e);self.assertEqual(e['version'],'1.1.0')
 def test_old_dali_drift_blocks(self):
  next(z for z in next(iter(self.b.values()))['plugins'] if z['id']=='dali2')['version']='9';self.assertRaises(ValueError,p.planned,self.x,self.b,'a'*40,1800000000)
 def test_scope_does_not_allow_other_replacement(self):
  out=p.planned(self.x,self.b,'a'*40,1800000000)
  for n in out:
   self.assertEqual([z for z in out[n]['plugins'] if z['id']!='dali2'],[z for z in self.b[n]['plugins'] if z['id']!='dali2'])
if __name__=='__main__':unittest.main()
