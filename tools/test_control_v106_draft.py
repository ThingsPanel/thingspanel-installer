"""Draft-only safety gates; unsigned test fixtures, no API/network or signer."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import stage_control_v106_draft as s
import test_control_v106_catalog_plan as fixtures

class DraftTest(unittest.TestCase):
    def setUp(self):
        self.review=s.load_review()
        self.fixture=fixtures.ControlPlanTest();self.fixture.setUp()

    def test_actual_lock_is_blocked_and_exact_six(self):
        self.assertEqual(len(s.assets(self.review['reviewed'])),6)
        with self.assertRaisesRegex(ValueError,'maintainer review'):
            s.authorize(self.review,'a'*64)
        self.review['root_review_receipt_sha256']='a'*64
        self.review['fritz_final_proof']=None
        with self.assertRaisesRegex(ValueError,'FRITZ production-parameter'):
            s.authorize(self.review,'a'*64)

    def test_tampered_candidate_pin_fails(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'tamper.json'
            self.review['reviewed']['fritz-aha-local']['handoff']['images']['amd64']['image_archive_size']+=1
            p.write_text(json.dumps(self.review))
            with self.assertRaisesRegex(ValueError,'receipt metadata changed'):s.load_review(p)

    def test_exact_fritz_final_receipt_gate_fixture_only(self):
        h=self.review['reviewed']['fritz-aha-local']['handoff']
        self.review['root_review_receipt_sha256']='a'*64
        # Reuse exact actual pinned proof metadata; only approval is fixture.
        s.authorize(self.review,'a'*64)
        for field,value in [('run',1),('attempt',2),('head_sha','c'*40),('receipt_sha256',''),('runtime_contract_sha256','d'*64)]:
            bad=copy.deepcopy(self.review);bad['fritz_final_proof'][field]=value
            self.assertRaises(ValueError,s.authorize,bad,'a'*64)

    def test_ci_failure_pending_attempt_or_wrong_source_rejected(self):
        data={'id':s.FINAL_FRITZ_RUN,'head_sha':s.FINAL_FRITZ_HEAD,'run_attempt':1,
            'path':'.github/workflows/acceptance-v1410.yml','status':'completed','conclusion':'success'}
        args=('ThingsPanel/thingspanel-connector-fritz-aha-local',s.FINAL_FRITZ_RUN,s.FINAL_FRITZ_HEAD,'acceptance-v1410.yml',1)
        with patch.object(s.staging,'gh_json',return_value=data):s.verify_run(*args)
        for k,v in [('status','in_progress'),('conclusion','failure'),('run_attempt',2),('head_sha','a'*40)]:
            with patch.object(s.staging,'gh_json',return_value=dict(data,**{k:v})):
                self.assertRaises(ValueError,s.verify_run,*args)

    def test_draft_scope_numeric_exact_unique_and_not_v105(self):
        with patch.object(s.staging,'gh_json') as gh,patch.object(s.staging,'release') as release:
            for tag in ('invalid','1/2','0',''):
                self.assertRaises(ValueError,s.draft_scope,tag,'a'*40)
            gh.assert_not_called()
            for rows in ([{'id':2,'tag_name':'plugin-connectors-v1.0.5'}],
                         [{'id':2,'tag_name':s.TAG},{'id':3,'tag_name':s.TAG}],
                         [{'id':3,'tag_name':s.TAG}]):
                gh.return_value=[rows]
                self.assertRaises(ValueError,s.draft_scope,'2','a'*40)
            release.assert_not_called()
            gh.return_value=[[{'id':2,'tag_name':s.TAG}]]
            s.draft_scope('2','a'*40)
            release.assert_called_once_with('2',s.TAG,'a'*40,True)

    def test_draft_inventory_rejects_wrong_or_missing_or_public_asset(self):
        expected=s.assets(self.review['reviewed'])
        valid={n:{'digest':'sha256:'+p['sha256'],'size':p['size'],'state':'uploaded','id':i}
                for i,(n,p) in enumerate(expected.items(),1)}
        s.staging.matches(valid,expected,True)
        name=next(iter(valid))
        for bad in (dict(valid,extra=valid[name]),{n:p for n,p in valid.items() if n!=name},
                    dict(valid,**{name:dict(valid[name],state='starter')})):
            self.assertRaises(ValueError,s.staging.matches,bad,expected,True)

    def test_unsigned_fixture_exact_bytes_and_output_scope(self):
        t=self.fixture
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)/'out'
            s.prior.write_unsigned(out,t.render())
            s.verify_output(out,t.lock,t.bases,t.reviewed,'a'*40)
            p=next(out.iterdir());original=p.read_bytes();p.write_bytes(original+b' ')
            self.assertRaises(ValueError,s.verify_output,out,t.lock,t.bases,t.reviewed,'a'*40)
            p.write_bytes(original)
            (out/'unreviewed.sig').write_bytes(b'fake')
            self.assertRaises(ValueError,s.verify_output,out,t.lock,t.bases,t.reviewed,'a'*40)

if __name__=='__main__':unittest.main()
