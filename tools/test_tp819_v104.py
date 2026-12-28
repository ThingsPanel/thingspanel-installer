import copy,json,pathlib,subprocess,tempfile,time,unittest
from types import SimpleNamespace
from unittest.mock import patch
import tp819_v104_catalog as c
import tp819_v104_release as rel
from pathlib import Path
# Preserve the exact public v1.0.3 inputs reviewed in the immutable release lock.
# The live Pages files may legitimately advance after the v1.0.4 release.
BASELINE_ROOT=Path(__file__).resolve().parent/'testdata/tp819-v103'
BASELINE_CATALOGS=BASELINE_ROOT/'plugins/connectors'
class Tp819(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.l=c.lock_data();cls.rev='8c8f924fe435203fd3a9ca5e70242ff1499f68ad'
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name);cls.trust=cls.root/'root.pem'
        import sys
        sys.path.insert(0,str(c.ROOT/'config/native'));import update
        cls.trust.write_bytes(update.PLUGIN_TRUST_PEM)
        with patch.object(c,'ROOT',BASELINE_ROOT):
            cls.b=c.baselines(cls.l,cls.trust)
        cls.now=int(time.time())
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_real_baseline_and_95_200(self):
        p=c.planned(self.l,self.b,self.rev,self.now)
        self.assertEqual(len(p),4);self.assertEqual(len(c.expected_inputs(self.l)),192)
        self.assertEqual(len(c.expected_inputs(self.l,False)),190)
        for (a,s),b in self.b.items():
            x=p[c.variant(a,s)];self.assertEqual(len(x['plugins']),95);self.assertEqual(x['plugins'][:69],b['plugins']);self.assertEqual(x['agent_sha256'],b['agent_sha256'])
        self.assertEqual(192+2*4,200)
    def test_wrong_trust(self):
        p=self.root/'wrong.pem';p.write_bytes(b'invalid')
        with patch.object(c,'ROOT',BASELINE_ROOT),self.assertRaisesRegex(ValueError,'wrong public trust root'):c.baselines(self.l,p)
    def test_monotonic_future_and_expiry(self):
        for value in (max(b['published_at'] for b in self.b.values()),self.now+1000):
            with self.assertRaises(ValueError):c.planned(self.l,self.b,self.rev,value)
        b=copy.deepcopy(self.b)
        for x in b.values():x['expires_at']=self.now-1
        with self.assertRaises(ValueError):c.planned(self.l,b,self.rev,self.now)
    def test_unsafe_env_defaults_and_unknown_overrides(self):
        a=self.l['candidates'][0]
        for mutate in (lambda x:x['template']['env'].append('HTTP_POLL_ALLOWED_CIDRS=0.0.0.0/0'),lambda x:x['template']['env_user']['HTTP_POLL_ALLOWED_CIDRS'].update(default='192.0.2.10/32'),lambda x:x['template']['env_user'].update(TP_MQTT_PASS={'secret':True,'required':True}),lambda x:x['template']['platform'].update(network_alias='backend'),lambda x:x['template'].update(mounts=['/']),lambda x:x['template'].update(version='1.0.0'),lambda x:x['images']['amd64'].update(image_archive_size=0)):
            y=copy.deepcopy(a);mutate(y)
            with self.assertRaises(ValueError):c.entry(y,self.rev)
    def test_no_existing_removal_or_duplicate(self):
        b=copy.deepcopy(self.b);b[('amd64','classic')]['plugins'].pop(0)
        with self.assertRaises(ValueError):c.planned(self.l,b,self.rev,self.now)
        l=copy.deepcopy(self.l);l['candidates'][1]=l['candidates'][0]
        with self.assertRaises(ValueError):c.planned(l,self.b,self.rev,self.now)
    def test_stage_bad_count_size_hash(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/'example.tar').write_bytes(b'abc')
            with self.assertRaises(ValueError):c.verify_inputs(self.l,p)
            with patch.object(c,'expected_inputs',return_value={'example.tar':('0'*64,3)}):
                with self.assertRaisesRegex(ValueError,'input digest/size'):c.verify_inputs(self.l,p,check_new=False)
            with patch.object(c,'expected_inputs',return_value={'example.tar':(c.hashbytes(b'abc'),4)}):
                with self.assertRaisesRegex(ValueError,'input digest/size'):c.verify_inputs(self.l,p,check_new=False)
            with patch.object(c,'expected_inputs',return_value={'example.tar':(c.hashbytes(b'abc'),3)}):
                c.verify_inputs(self.l,p,check_new=False)
    def test_remote_conflict_or_missing(self):
        assets={'a':(Path('/tmp/a'),'a'*64,8)}
        with patch.object(rel,'remote',return_value={'a':{'digest':'sha256:'+'0'*64,'size':8}}):
            with self.assertRaisesRegex(ValueError,'conflicting'):rel.verify_remote(assets,{},True)
        with patch.object(rel,'remote',return_value={}):
            with self.assertRaisesRegex(ValueError,'incomplete'):rel.verify_remote(assets,{},True)
    def test_phase_unauthorized_and_bad_smoke_do_not_activate(self):
        assets={}
        args=SimpleNamespace(phase='publish',authorized_tag=None)
        with patch.object(rel,'gh') as gh:
            with self.assertRaises(ValueError):rel.phase(args,assets)
            gh.assert_not_called()
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'stage'
            args=SimpleNamespace(phase='activate-stage',authorized_tag=c.TAG,activation_stage=target,smoke=None,smoke_sha256=None,release_id='500216035',revision=self.rev,trust_root=self.trust)
            with patch.object(c,'verify_live_baseline'),patch.object(c,'fetch_market'),patch.object(rel,'release',return_value={'isDraft':False}),patch.object(rel,'verify_remote'),patch.object(rel,'head_public') as head:
                with self.assertRaisesRegex(ValueError,'smoke'):rel.phase(args,assets)
                self.assertFalse(target.exists());head.assert_not_called()
    def test_fake_smoke_run_or_artifact_blocks_activation(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/'stage';proof=Path(d)/'smoke.txt';proof.write_text('unverified text')
            args=SimpleNamespace(phase='activate-stage',authorized_tag=c.TAG,activation_stage=dest,smoke=proof,smoke_sha256=c.sha(proof),smoke_run='123',revision=self.rev,release_id='500216035',trust_root=self.trust)
            run={'status':'completed','conclusion':'success','headSha':self.rev,'workflowName':'TP819 P001 official signed release / Pages stock smoke (read-only)','attempt':1,'event':'workflow_dispatch'}
            meta={'path':'.github/workflows/wrong.yml','workflow_id':1,'head_branch':'main','head_sha':self.rev,'run_attempt':1,'event':'workflow_dispatch','status':'completed','conclusion':'success'}
            with patch.object(c,'verify_live_baseline'),patch.object(c,'fetch_market'),patch.object(rel,'release',return_value={'isDraft':False}),patch.object(rel,'verify_remote'),patch.object(rel,'head_public') as head,patch.object(rel,'gh',side_effect=[json.dumps(run),json.dumps(meta),json.dumps({'id':1})]):
                with self.assertRaisesRegex(ValueError,'workflow path'):rel.phase(args,{})
                self.assertFalse(dest.exists());head.assert_not_called()
            meta['path']='.github/workflows/tp819-v104-p001-official-smoke.yml'
            def gh(*a):
                if a[:2]==('run','view'):return json.dumps(run)
                if a[0]=='api' and '/actions/runs/' in a[1]:return json.dumps(meta)
                if a[0]=='api':return json.dumps({'id':1})
                if a[:2]==('run','download'):
                    self.assertIn('P001-official-signed-release-123-1',a)
                    (Path(a[-1])/'acceptance.txt').write_text('wrong authenticated artifact')
                    return ''
                raise AssertionError(a)
            with patch.object(c,'verify_live_baseline'),patch.object(c,'fetch_market'),patch.object(rel,'release',return_value={'isDraft':False}),patch.object(rel,'verify_remote'),patch.object(rel,'head_public') as head,patch.object(rel,'gh',side_effect=gh):
                with self.assertRaisesRegex(ValueError,'artifact SHA'):rel.phase(args,{})
                self.assertFalse(dest.exists());head.assert_not_called()
    def test_live_catalog_gate_requires_distinct_previous_and_new_id(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location('catalog_baseline',c.ROOT/'tools/tp819-smoke/catalog_baseline.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        module.check([{'id':'http-adapter','version':'1.2.1'},{'id':'http-poll','version':'1.0.1'}])
        for rows in ([{'id':'http-poll','version':'1.0.1'}],[{'id':'http-adapter','version':'1.2.0'},{'id':'http-poll','version':'1.0.1'}],[{'id':'http-adapter','version':'1.2.1'},{'id':'http-poll','version':'1.0.1'},{'id':'http-poll','version':'1.0.1'}]):
            with self.assertRaises(AssertionError):module.check(rows)
    def test_exact_numeric_release_identity(self):
        import json
        good={'id':500216035,'tag_name':c.TAG,'target_commitish':self.rev,'draft':True,'upload_url':'https://uploads.github.com/repos/ThingsPanel/thingspanel-installer/releases/500216035/assets{?name,label}'}
        with patch.object(rel,'gh',return_value=json.dumps(good)) as call:
            result=rel.release('500216035',self.rev)
            call.assert_called_once_with('api','repos/ThingsPanel/thingspanel-installer/releases/500216035')
            self.assertTrue(result['isDraft'])
        for field,value in [('id',500216036),('tag_name','plugin-connectors-v1.0.3'),('target_commitish','main'),('target_commitish','0'*40),('draft','true'),('upload_url','https://evil.invalid/assets{?name,label}')]:
            bad={**good,field:value}
            with patch.object(rel,'gh',return_value=json.dumps(bad)):
                with self.assertRaises(ValueError):rel.release('500216035',self.rev)
        with patch.object(rel,'gh') as call:
            for raw in ('0','../123','abc','','-1'):
                with self.assertRaises(ValueError):rel.release(raw,self.rev)
            call.assert_not_called()
    def test_draft_state_and_partial_conflict_never_upload(self):
        from types import SimpleNamespace
        assets={'good.tar':(Path('/tmp/good.tar'),'a'*64,8),'new.tar':(Path('/tmp/new.tar'),'b'*64,9)}
        args=SimpleNamespace(phase='upload',authorized_tag=c.TAG,release_id='500216035',revision=self.rev,trust_root=self.trust)
        live={'databaseId':500216035,'isDraft':False}
        with patch.object(c,'verify_live_baseline'),patch.object(c,'fetch_market'),patch.object(rel,'release',return_value=live),patch.object(rel,'upload_asset') as upload:
            with self.assertRaisesRegex(ValueError,'draft'):rel.phase(args,assets)
            upload.assert_not_called()
        draft={'databaseId':500216035,'isDraft':True}
        with patch.object(c,'verify_live_baseline'),patch.object(c,'fetch_market'),patch.object(rel,'release',return_value=draft),patch.object(rel,'remote',return_value={'good.tar':{'digest':'sha256:'+'0'*64,'size':8}}),patch.object(rel,'upload_asset') as upload:
            with self.assertRaisesRegex(ValueError,'conflicting'):rel.phase(args,assets)
            upload.assert_not_called()
        # Exact pre-existing partial asset may resume; only missing asset uploaded.
        exact={'good.tar':{'digest':'sha256:'+'a'*64,'size':8}}
        full={**exact,'new.tar':{'digest':'sha256:'+'b'*64,'size':9}}
        with patch.object(c,'verify_live_baseline'),patch.object(c,'fetch_market'),patch.object(rel,'release',return_value=draft),patch.object(rel,'remote',side_effect=[exact,full]),patch.object(rel,'upload_asset') as upload:
            rel.phase(args,assets)
            upload.assert_called_once_with(draft,'new.tar',Path('/tmp/new.tar'),'b'*64,9)
    def test_numeric_upload_receipt_and_endpoint(self):
        import json
        info={'uploadURL':'https://uploads.github.com/repos/ThingsPanel/thingspanel-installer/releases/500216035/assets{?name,label}'}
        reply={'name':'archive.tar','size':8,'digest':'sha256:'+'a'*64}
        with patch.object(rel,'gh',return_value=json.dumps(reply)) as call:
            rel.upload_asset(info,'archive.tar',Path('/tmp/archive.tar'),'a'*64,8)
            call.assert_called_once_with('api','-X','POST','https://uploads.github.com/repos/ThingsPanel/thingspanel-installer/releases/500216035/assets?name=archive.tar','-H','Content-Type: application/octet-stream','--input','/tmp/archive.tar')
        with patch.object(rel,'gh',return_value=json.dumps({**reply,'digest':'sha256:'+'b'*64})):
            with self.assertRaises(ValueError):rel.upload_asset(info,'archive.tar',Path('/tmp/archive.tar'),'a'*64,8)
    def test_empty_draft_gate_actual_jq_predicate(self):
        import json
        workflow=(c.ROOT/'.github/workflows/tp819-v104-connectors.yml').read_text()
        predicate=workflow.split("jq -e --arg id \"$DRAFT_RELEASE_ID\" --arg sha \"$GITHUB_SHA\" '",1)[1].split("'",1)[0].strip()
        good={'id':500216035,'tag_name':c.TAG,'draft':True,'target_commitish':self.rev,'assets':[]}
        def run(obj):return subprocess.run(['jq','-e','--arg','id','500216035','--arg','sha',self.rev,predicate],input=json.dumps(obj),text=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode
        self.assertEqual(run(good),0)
        for field,value in [('id',500216036),('tag_name',c.OLD),('draft',False),('draft','true'),('target_commitish','main'),('target_commitish','0'*40),('assets',[{'name':'unexpected.tar'}]),('assets',None)]:
            self.assertNotEqual(run({**good,field:value}),0)
    def test_live_official_stock_client_exact_signatures_and_cleanup(self):
        seen=[]
        def download(url,p,limit):
            name=url.rsplit('/',1)[-1]
            self.assertTrue(url.startswith('https://install.thingspanel.io/plugins/connectors/'))
            self.assertEqual(limit,c.connector_bundle.MAX_SIGNATURE_BYTES if name.endswith('.sig') else c.connector_bundle.MAX_CATALOG_BYTES)
            p.write_bytes((BASELINE_CATALOGS/name).read_bytes());seen.append(p)
        with patch.object(c.connector_bundle,'_download_stream',side_effect=download):
            c.verify_live_baseline(self.l,self.trust)
        self.assertEqual(len(seen),8)
        self.assertTrue(all(not p.parent.exists() for p in seen))
    def test_live_official_helper_403_no_fallback_or_temp_leak(self):
        import urllib.error
        seen=[]
        def denied(url,p,limit):
            seen.append(p)
            raise urllib.error.HTTPError(url,403,'Forbidden',{},None)
        with patch.object(c.connector_bundle,'_download_stream',side_effect=denied) as f,patch.object(c.urllib.request,'urlopen') as generic:
            with self.assertRaises(urllib.error.HTTPError):c.verify_live_baseline(self.l,self.trust)
            self.assertEqual(f.call_count,1);generic.assert_not_called()
        self.assertFalse(seen[0].parent.exists())
    def test_live_hash_or_signature_mismatch_fail_closed_cleanup(self):
        seen=[]
        def bad_hash(url,p,limit):
            p.write_bytes(b'unexpected');seen.append(p)
        with patch.object(c.connector_bundle,'_download_stream',side_effect=bad_hash):
            with self.assertRaisesRegex(ValueError,'live previous catalog changed'):c.verify_live_baseline(self.l,self.trust)
        self.assertFalse(seen[0].parent.exists())
        # Even if a malicious hand-edited lock were to match corrupt .sig bytes,
        # official signature verification must block independently.
        altered=copy.deepcopy(self.l);bad=b'bad signature';altered['baselines']['linux/amd64/classic']['signature_sha256']=c.hashbytes(bad)
        seen.clear()
        def bad_signature(url,p,limit):
            n=url.rsplit('/',1)[-1];p.write_bytes(bad if n.endswith('.sig') else (BASELINE_CATALOGS/n).read_bytes());seen.append(p)
        with patch.object(c.connector_bundle,'_download_stream',side_effect=bad_signature):
            with self.assertRaises(Exception):c.verify_live_baseline(altered,self.trust)
        self.assertTrue(all(not p.parent.exists() for p in seen))
    def test_baseline_unchanged_and_preparation_scope(self):
        # Current production workflow files are not modified by this module;
        # new workflow has only manual dispatch and main/repo+approved tag guards.
        w=(c.ROOT/'.github/workflows/tp819-v104-connectors.yml').read_text()
        self.assertIn('workflow_dispatch:',w);self.assertNotIn('pull_request:',w);self.assertNotIn('push:',w)
        self.assertEqual(w.count("github.ref == 'refs/heads/main'"),4)
        self.assertIn('needs: verify-draft',w)
        self.assertIn('authorized_draft_release_id',w)
        self.assertEqual(w.count('secrets.TP_PLUGIN_CATALOG_SIGNING_KEY'),1)
        self.assertIn('contents: read',w);self.assertEqual(w.count('contents: write'),2)
        gate=w.split('  verify-draft:',1)[1].split('  prepare:',1)[0]
        self.assertNotIn('checkout',gate.replace('no checkout','')); self.assertNotIn('secrets.',gate);self.assertNotIn(' -X ',gate)
        self.assertIn('and (.assets|type=="array" and length==0)',gate)
        self.assertNotIn('actions/download-artifact@v4',w)
        self.assertEqual(w.count('actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093'),3)
        self.assertNotIn('tp819_v104_release.py publish',w);self.assertNotIn('activate-stage',w)
if __name__=='__main__':unittest.main(verbosity=2)
