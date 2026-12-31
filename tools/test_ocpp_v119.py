"""Offline tests on pinned actual v117 and OCPP inputs; no signing key or remote operation."""
import copy,os,tempfile,time,unittest,json
from unittest.mock import patch
from pathlib import Path
import plan_ocpp_v119 as p
import stage_ocpp_v119 as s
import sys
sys.path.insert(0,str(p.ROOT/'config/native'))
import update
class PlanTest(unittest.TestCase):
 def setUp(self):
  self.x=p.review_inputs();self.tmp=tempfile.TemporaryDirectory()
  self.addCleanup(self.tmp.cleanup);self.trust=Path(self.tmp.name)/'root.pem';self.trust.write_bytes(update.PLUGIN_TRUST_PEM)
  self.b=p.baselines(self.x,self.trust)
 def test_exact_hold_blocks(self):
  held=copy.deepcopy(self.x);held['status']='HOLD_NO_DRAFT_NO_INDEPENDENT_FINAL_REVIEW';held['draft']['id']=None
  target=Path(self.tmp.name)/'held.json';target.write_text(json.dumps(held))
  with patch.object(p,'LOCK',target),self.assertRaisesRegex(ValueError,'HOLD'):
   p.lock()
 def test_final_lock_or_hold_contract(self):
  if self.x['status']!='FINAL_REVIEWED_INPUTS':
   with self.assertRaisesRegex(ValueError,'HOLD'):p.lock()
   return
  self.assertEqual(p.lock(),self.x)
  receipt=p.ROOT/'packaging/ocpp-v119-root-review.json'
  with patch.dict(os.environ,{'DRAFT':str(self.x['draft']['id'])}):
   s.review(self.x,s.digest(receipt))
   with self.assertRaises(ValueError):s.review(self.x,'0'*64)
  for wrong in ('draft','acceptance'):
   bad=copy.deepcopy(self.x)
   if wrong=='draft':bad['draft']['candidate_assets']['ocpp-image-linux-amd64.tar']['sha256']='0'*64
   else:bad['acceptance']['sha256']='0'*64
   target=Path(self.tmp.name)/'tampered.json';target.write_text(json.dumps(bad))
   with patch.object(p,'LOCK',target),self.assertRaises(ValueError):p.lock()
 def test_replace_only(self):
  d=p.planned(self.x,self.b,p.MAIN,max(q['published_at'] for q in self.b.values())+1)
  for n,b in self.b.items():
   old={x['id']:x for x in b['plugins']};new={x['id']:x for x in d[n]['plugins']}
   self.assertEqual(set(old),set(new));self.assertEqual({k for k in old if old[k]!=new[k]},{'ocpp'});self.assertEqual(old['sunspec'],new['sunspec']);self.assertEqual(new['sunspec']['version'],'1.0.0')
   self.assertEqual(new['ocpp']['version'],'2.0.0');self.assertEqual(new['ocpp']['installer_commit'],p.MAIN)
   a='arm64' if 'arm64' in n else 'amd64';z=self.x['candidate']['images'][a]
   self.assertEqual(new['ocpp']['image_id'],z['manifest_id' if '-containerd' in n else 'image_id'])
   self.assertEqual(d[n]['release_tag'],p.TAG);self.assertEqual(b['agent_sha256'],d[n]['agent_sha256']);self.assertEqual(b['expires_at'],d[n]['expires_at'])
 def test_210_binary_plan(self):
  rows=s.expected_binary(self.x)
  self.assertEqual(len(rows),202)
  cp=s.candidate_pins(self.x)
  unchanged={k:v for k,v in self.x['previous_release']['assets'].items() if (k.endswith('.tar') or k.startswith('tp-agent-linux-')) and k not in cp}
  self.assertEqual(len(unchanged),200);self.assertEqual(rows,{**unchanged,**cp})
  self.assertEqual(len(rows)+8,210)
 def test_no_revision_or_time_drift(self):
  for r,t in [('unreviewed',int(time.time())),(p.MAIN,max(q['published_at'] for q in self.b.values()))]:
   with self.assertRaises(ValueError):p.planned(self.x,self.b,r,t)
 def test_prior_drift_rejected(self):
  for variant in ('missing','duplicate','old-version','env'):
   b=copy.deepcopy(self.b);q=next(iter(b.values()));old=next(z for z in q['plugins'] if z['id']=='ocpp')
   if variant=='missing':q['plugins'].remove(old)
   elif variant=='duplicate':q['plugins'].append(old)
   elif variant=='old-version':old['version']='2.0.0'
   else:old['env'].append('INJECT=bad')
   with self.assertRaises(ValueError):p.planned(self.x,b,p.MAIN,max(z['published_at'] for z in b.values())+1)
 def test_original_source_and_raw_receipts_distinct(self):
  self.assertEqual(self.x['source_stock']['source_commit'],p.SOURCE_STOCK)
  self.assertNotEqual(p.SOURCE_STOCK,p.SOURCE)
  for section,key in [('source_stock','source_commit'),('source_stock','sha256'),('acceptance','sha256'),('acceptance','source_artifact'),('acceptance','test_revision')]:
   bad=copy.deepcopy(self.x);bad[section][key]='0'*64
   target=Path(self.tmp.name)/'tampered-receipt.json';target.write_text(json.dumps(bad))
   with patch.object(p,'LOCK',target),self.assertRaises(ValueError):p.review_inputs()
 def test_draft_and_review_still_hold(self):
  if self.x['status']=='FINAL_REVIEWED_INPUTS':return
  self.assertIsNone(self.x['draft']['id'])
  self.assertTrue(all(a['asset_id'] is None for a in self.x['draft']['candidate_assets'].values()))
  r=p.ROOT/'packaging/ocpp-v119-root-review.json'
  self.assertIsNone(json.loads(r.read_text())['draft_id'])
  with self.assertRaises(ValueError):s.review(self.x,s.digest(r))
  bad=copy.deepcopy(self.x);bad['status']='FINAL_REVIEWED_INPUTS'
  target=Path(self.tmp.name)/'missing-ids.json';target.write_text(json.dumps(bad))
  with patch.object(p,'LOCK',target),self.assertRaisesRegex(ValueError,'missing actual new numeric draft'):p.lock()
 def test_sibling_stage_rejects_sunspec_drift(self):
  b=copy.deepcopy(self.b);q=next(iter(b.values()));next(z for z in q['plugins'] if z['id']=='sunspec')['version']='2.0.0'
  with self.assertRaisesRegex(ValueError,'other99'):p.planned(self.x,b,p.MAIN,max(z['published_at'] for z in b.values())+1)
 def test_real_archives_if_provided(self):
  if not os.environ.get('OCPP_LOCAL_ARCHIVES'):self.skipTest('local-only actual archives not checked into plan')
  for a,z in self.x['candidate']['images'].items():p.archive(Path(os.environ['OCPP_LOCAL_ARCHIVES'])/z['release_asset'],a,self.x)
if __name__=='__main__':unittest.main()
