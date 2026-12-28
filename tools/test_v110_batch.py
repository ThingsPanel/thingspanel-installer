"""Private exact two-target draft review gates; no fake production pins, signature or network."""
import copy,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import plan_v110_batch as p
import stage_v110_batch_draft as s

class ExactBatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).resolve().parents[1]
        sys.path.insert(0,str(root/'config/native'))
        import update
        cls.temp=tempfile.TemporaryDirectory();trust=Path(cls.temp.name)/'root.pem';trust.write_bytes(update.PLUGIN_TRUST_PEM)
        cls.lock,cls.b=p.base(bdir=root/'tools/testdata/tp819-v109/plugins/connectors',trust=trust)
        cls.h={name:json.loads((root/'packaging'/('v110-'+p.TASKS[name].lower()+'-handoff.json')).read_text()) for name in p.SCOPE}
        cls.rows={name:{k:json.loads((root/'packaging'/('v110-'+p.TASKS[name].lower()+'-'+f+'.json')).read_text()) for k,f in [('prelock','prelock'),('handoff','handoff'),('manifest','manifest-HOLD')]} for name in p.SCOPE}
        cls.now=next(iter(cls.b.values()))['published_at']+1
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def test_current_genuine_baseline_counts_and_exact_runtime(self):
        self.assertEqual(len(self.lock['previous_assets']),200)
        self.assertEqual(len(self.b),4)
        for (arch,store),c in self.b.items():
            self.assertEqual(len(c['plugins']),95)
            self.assertEqual(sum(x['id'] not in p.SCOPE for x in c['plugins']),93)
            self.assertEqual(next(x['version'] for x in c['plugins'] if x['id']=='http-poll'),'1.1.1')
            for name in p.SCOPE:p.runtime_contract(name,next(x for x in c['plugins'] if x['id']==name),self.h[name]['template'])
    def test_exact_both_real_candidates_pure_transform(self):
        self.assertEqual(p.digest(s.PRELOCK),s.PRELOCK_SHA)
        result=p.plan_catalogs(self.lock,self.b,self.rows,'e'*40,self.now)
        self.assertEqual(len(result),4)
        self.assertEqual(len(p.target_pins(self.rows)),4)
        for (a,store),cat in result.items():
            old=self.b[a,store]
            self.assertEqual([x for x in cat['plugins'] if x['id'] not in p.SCOPE],[x for x in old['plugins'] if x['id'] not in p.SCOPE])
            self.assertEqual(sum(x['id'] not in p.SCOPE for x in cat['plugins']),93)
            self.assertEqual([x['id'] for x in cat['plugins'] if x['id'] in p.SCOPE],['homematic-local','shelly-local'])
            self.assertEqual(cat['expires_at'],old['expires_at'])
            for e in cat['plugins']:
                name=e['id']
                if name not in p.SCOPE:continue
                h=self.rows[name]['handoff'];img=h['images'][a]
                self.assertEqual(e['version'],p.NEW_VERSIONS[name])
                self.assertEqual(e['image_id'],img['image_id' if store=='classic' else 'manifest_id'])
                self.assertEqual(e['description'],self.rows[name]['prelock']['catalog_display_only']['description'])
                self.assertIn('未进行真机验收',e['description'])
                self.assertEqual(e['env'],next(x['env'] for x in old['plugins'] if x['id']==name))
    def test_independent_candidate_hash_or_source_drift_denied(self):
        for name in p.SCOPE:
            for change in (
                lambda r:r['handoff']['images']['amd64'].update(image_archive_sha256='0'*64),
                lambda r:r['handoff'].update(source_commit='a'*40),
                lambda r:r['handoff']['images'].pop('arm64'),
                lambda r:r['manifest'].update(version='9.9.9'),
                lambda r:r['handoff']['template']['env_user'][p.CIDRS[name]].update(default='0.0.0.0/0'),
                lambda r:r['prelock']['source_merge'].update(parents=['b'*40])):
                rows=copy.deepcopy(self.rows);change(rows[name])
                with self.assertRaises(ValueError):p.plan_catalogs(self.lock,self.b,rows,'e'*40,self.now)
    def test_four_numeric_ids_wrong_id_denied(self):
        # Synthetic inventory metadata only; never actual draft, no fake archive pins.
        targets=p.target_pins(self.rows)
        pins={n:{'asset_id':100+i,'sha256':v['sha256'],'size':v['size'],'state':'uploaded'} for i,(n,v) in enumerate(targets.items())}
        remote={n:{'id':v['asset_id'],'digest':'sha256:'+v['sha256'],'size':v['size'],'state':'uploaded'} for n,v in pins.items()}
        s.verify_candidate_ids(remote,pins)
        bad=copy.deepcopy(remote);bad[next(iter(bad))]['id']+=99
        with self.assertRaises(ValueError):s.verify_candidate_ids(bad,pins)
        bad=copy.deepcopy(remote);bad.pop(next(iter(bad)))
        with self.assertRaises(ValueError):s.verify_candidate_ids(bad,pins)
    def test_final_lock_exact_root_evidence(self):
        l=s.review(s.APPROVED_RECEIPT,s.APPROVED_DRAFT)
        self.assertEqual(l['draft_id'],501276932)
        self.assertEqual({k:v['asset_id'] for k,v in l['candidate_asset_pins'].items()},{
            'homematic-local-image-linux-amd64.tar':960086976,'homematic-local-image-linux-arm64.tar':960088409,
            'shelly-local-image-linux-amd64.tar':960088709,'shelly-local-image-linux-arm64.tar':960090347})
        for receipt,draft in (('a'*64,s.APPROVED_DRAFT),(s.APPROVED_RECEIPT,'501173590')):
            with patch.object(s.staging,'gh_json') as remote,self.assertRaises(ValueError):s.review(receipt,draft)
            remote.assert_not_called()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);files=[s.LOCK,s.LOCK.with_name('v110-batch-root-review.json')]
            for source in files:(root/source.name).write_bytes(source.read_bytes())
            altered=copy.deepcopy(l);altered['candidate_asset_pins']['shelly-local-image-linux-amd64.tar']['asset_id']+=1
            (root/s.LOCK.name).write_text(json.dumps(altered))
            with patch.object(s,'LOCK',root/s.LOCK.name),patch.object(s.staging,'gh_json') as remote,self.assertRaises(ValueError):
                s.review(s.APPROVED_RECEIPT,s.APPROVED_DRAFT)
            remote.assert_not_called()
    def test_prepare_denies_actual_wrong_asset_id_before_download(self):
        l=s.review(s.APPROVED_RECEIPT,s.APPROVED_DRAFT);pins=l['candidate_asset_pins']
        remote={n:{'id':p['asset_id'],'digest':'sha256:'+p['sha256'],'size':p['size'],'state':p['state']} for n,p in pins.items()}
        remote[next(iter(remote))]['id']+=1
        with tempfile.TemporaryDirectory() as d,patch.object(s,'old_assets',return_value={}),patch.object(s,'draft_scope'),patch.object(s.staging,'asset_inventory',return_value=remote),patch.object(s.staging,'download') as download:
            with self.assertRaises(ValueError):s.prepare(self.lock,self.b,self.rows,s.APPROVED_DRAFT,'e'*40,Path(d)/'images',Path(d)/'out',pins)
            download.assert_not_called()
    def test_stage_denies_actual_wrong_asset_id_before_upload(self):
        l=s.review(s.APPROVED_RECEIPT,s.APPROVED_DRAFT);pins=l['candidate_asset_pins']
        remote={n:{'id':p['asset_id'],'digest':'sha256:'+p['sha256'],'size':p['size'],'state':p['state']} for n,p in pins.items()}
        remote[next(iter(remote))]['id']+=1
        # Synthetic tiny local paths only exercise pre-upload gate. No real signing.
        with tempfile.TemporaryDirectory() as d:
            images=Path(d)/'images';out=Path(d)/'out';images.mkdir();out.mkdir()
            for n in self.lock['previous_assets']:
                path=(images if n.endswith('.tar') or n.startswith('tp-agent-linux-') else out)/n
                path.write_bytes(b'x')
            with patch.object(s,'old_assets',return_value={}),patch.object(s,'draft_scope'),patch.object(s,'verify_images'),patch.object(s,'verify_output'),patch.object(s.staging,'asset_inventory',return_value=remote),patch.object(s.staging,'matches',return_value=remote),patch.object(s.staging,'gh_json') as upload:
                with self.assertRaises(ValueError):s.stage(self.lock,self.b,self.rows,s.APPROVED_DRAFT,'e'*40,images,out,Path(d)/'trust',pins)
                upload.assert_not_called()
    def test_each_exact_live_source_and_ci_artifact_gate(self):
        response=[]
        for name,row in self.rows.items():
            pre=row['prelock'];sm=pre['source_merge']
            response.extend([{'sha':pre['source_commit'],'commit':{'tree':{'sha':sm['tree']}}},{'sha':sm['sha'],'commit':{'tree':{'sha':sm['tree']}},'parents':[{'sha':q} for q in sm['parents']]}])
            for q in pre['proofs']:
                response.extend([{'id':q['run'],'head_sha':q['head_sha'],'path':q['workflow'],'run_attempt':q['attempt'],'status':'completed','conclusion':'success'},{'id':q['artifact_id'],'expired':False,'digest':'sha256:'+q['artifact_sha256'],'workflow_run':{'id':q['run'],'head_sha':q['head_sha']}}])
        with patch.object(s.staging,'gh_json',side_effect=response):s.live_proofs({'reviewed':self.rows})
        bad=copy.deepcopy(response);bad[-1]['digest']='sha256:'+'0'*64
        with patch.object(s.staging,'gh_json',side_effect=bad),self.assertRaises(ValueError):s.live_proofs({'reviewed':self.rows})
    def test_each_runtime_drift_denied(self):
        for name in p.SCOPE:
            old=next(x for x in self.b['amd64','classic']['plugins'] if x['id']==name)
            for change in (lambda t:t['env'].__setitem__(-1,'SERVICE_SYNC_INTERVAL=5s'),lambda t:t['env_user'][p.CIDRS[name]].update(default='0.0.0.0/0'),lambda t:t['platform'].update(binding='other')):
                t=copy.deepcopy(self.h[name]['template']);change(t)
                with self.assertRaises(ValueError):p.runtime_contract(name,old,t)
    def test_no_single_or_extra_target(self):
        for rows in ({},{'homematic-local':{}},{'shelly-local':{}},{'homematic-local':{},'shelly-local':{},'unrelated':{}}):
            with self.assertRaises(ValueError):p.target_pins(rows)
    def test_missing_lock_denies_before_network(self):
        with tempfile.TemporaryDirectory() as d,patch.object(s,'LOCK',Path(d)/'absent.json'),patch.object(s.staging,'gh_json') as remote:
            argv=['stage_v110_batch_draft.py','prepare','--revision','e'*40,'--approved-revision','e'*40,'--authorized-tag',s.TAG,'--draft','100','--review-receipt','a'*64,'--out',d+'/out','--images',d+'/images','--trust-root',d+'/trust']
            with patch.object(sys,'argv',argv), self.assertRaises(ValueError):s.main()
            remote.assert_not_called()
    def test_workflow_exact_dispatch_only(self):
        w=(s.ROOT/'.github/workflows/v110-batch-draft-signing.yml').read_text()
        self.assertIn('workflow_dispatch:',w);self.assertNotIn('  push:',w);self.assertNotIn('  pull_request:',w)
        self.assertEqual(w.count("inputs.authorized_release_tag == 'plugin-connectors-v1.0.10'"),3)
        self.assertEqual(w.count("github.repository == 'ThingsPanel/thingspanel-installer'"),3)
        self.assertEqual(w.count('inputs.approved_revision == github.sha'),3)
if __name__=='__main__':unittest.main()
