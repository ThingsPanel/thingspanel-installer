"""Structural offline tests; fake hash fixtures NEVER output or signed."""
import copy,unittest,time,tempfile,sys
from pathlib import Path
import plan_shelly_v108 as p
class Plan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).resolve().parents[1]
        sys.path.insert(0,str(root/'config/native'))
        import update
        cls.temp=tempfile.TemporaryDirectory();trust=Path(cls.temp.name)/'root.pem';trust.write_bytes(update.PLUGIN_TRUST_PEM)
        cls.lock,cls.b=p.base(bdir=root/'tools/testdata/tp819-v107/plugins/connectors',trust=trust)
        cls.old=next(x for x in cls.b[('amd64','classic')]['plugins'] if x['id']==p.ID)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def sample(self):
        t=copy.deepcopy(self.old);t['version']='1.0.3'
        # Deliberately fake pins solely for pure transformation tests.
        h={'id':p.ID,'source_commit':'f'*40,'version':'1.0.3','template':t,'images':{}}
        for i,a in enumerate(p.ARCHES):
            h['images'][a]={'release_asset':p.plugin_bundle._release_image_name(p.ID,a),'image_id':'sha256:'+str(i+1)*64,'manifest_id':'sha256:'+str(i+3)*64,'image_archive_sha256':str(i+5)*64,'image_archive_size':123}
        m={'plugin_id':p.ID,'version':'1.0.3','name':'synthetic plan test','summary':'synthetic plan test'}
        now=max(c['published_at'] for c in self.b.values())+1
        return h,m,now
    def planned(self,h,m,now):return p.plan_catalogs(self.lock,self.b,h,m,'e'*40,now)
    def test_exact_94(self):
        h,m,now=self.sample();result=self.planned(h,m,now)
        self.assertEqual(len(result),4)
        for k,v in result.items():
            self.assertEqual([x for x in v['plugins'] if x['id']!=p.ID],[x for x in self.b[k]['plugins'] if x['id']!=p.ID])
            e=next(x for x in v['plugins'] if x['id']==p.ID)
            self.assertEqual(e['env'],self.old['env']);self.assertEqual(e['env_user'],self.old['env_user'])
            self.assertEqual(e['image_id'],h['images'][k[0]]['image_id' if k[1]=='classic' else 'manifest_id'])
        self.assertEqual(self.old['version'],'1.0.2')
    def test_reject_runtime_drift(self):
        for fn in (lambda t:t['env'].__setitem__(-1,'SERVICE_SYNC_INTERVAL=5s'),lambda t:t['env'].append('SHELLY_ALLOWED_CIDRS=192.0.2.10/32'),lambda t:t['env_user']['SHELLY_ALLOWED_CIDRS'].update(required=False),lambda t:t['env_user']['SHELLY_ALLOWED_CIDRS'].update(default='0.0.0.0/0'),lambda t:t['platform'].update(service_identifier='other')):
            h,m,now=self.sample();fn(h['template'])
            with self.assertRaises(ValueError):self.planned(h,m,now)
    def test_reject_duplicate_or_missing_arch(self):
        h,m,now=self.sample();h['images'].pop('arm64')
        with self.assertRaises(ValueError):self.planned(h,m,now)
        h,m,now=self.sample();i=h['images']['amd64'];i['manifest_id']=i['image_id']
        with self.assertRaises(ValueError):self.planned(h,m,now)
    def test_reject_old_image_or_source(self):
        h,m,now=self.sample();h['source_commit']=p.OLD_SOURCE
        with self.assertRaises(ValueError):self.planned(h,m,now)
        h,m,now=self.sample();h['images']['amd64']['image_archive_sha256']=self.old['image_archive_sha256']
        with self.assertRaises(ValueError):self.planned(h,m,now)
    def test_reject_wrong_target_and_delivery(self):
        h,m,now=self.sample(); h['template']['delivery']='bundled'
        with self.assertRaises(ValueError): self.planned(h,m,now)
        h,m,now=self.sample(); h['id']='sessy-local'
        with self.assertRaises(ValueError): self.planned(h,m,now)
    def test_input_lock_tamper_rejects(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'lock.json'; l=copy.deepcopy(self.lock)
            l['previous_assets']['tp-agent-linux-amd64']['asset_id']=0
            path.write_text(json.dumps(l))
            with self.assertRaises(ValueError): p.base(lock_path=path)
if __name__=='__main__':unittest.main()
