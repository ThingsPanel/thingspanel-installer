"""Offline unit tests for exact P041 review-only append. Never sign, upload or write catalogs."""
import copy,json,pathlib,time,unittest,tempfile,sys
from unittest.mock import patch
import plan_v112_p041 as p
import stage_v112_p041_draft as stage
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pre,cls.h,cls.m,cls.template=p.prelock()
        cls.temp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.temp.cleanup)
        sys.path.insert(0,str(p.ROOT/'config/native'));import update
        cls.trust=pathlib.Path(cls.temp.name)/'stock-root.pem';cls.trust.write_bytes(update.PLUGIN_TRUST_PEM)
        cls.b=p.baselines(cls.pre,cls.trust,base_dir=p.ROOT/'tools/testdata/tp819-v111/plugins/connectors')
    def test_exact_draft_signer_authority_only(self):
        self.assertEqual(self.pre['pending']['market_receipt_id'] if 'market_receipt_id' in self.pre['pending'] else self.pre['pending']['approved_public_market_manifest'],None)
        self.assertEqual(stage.APPROVED_DRAFT,'501707159')
        lock,extra=stage.review(stage.APPROVED_DRAFT,stage.APPROVED_RECEIPT)
        self.assertEqual(len(lock['candidate_asset_pins']),4);self.assertIsNotNone(extra)
        for draft,receipt in (('1',stage.APPROVED_RECEIPT),(stage.APPROVED_DRAFT,'0'*64)):
            with self.assertRaises(ValueError):stage.review(draft,receipt)
        for key in ('APPROVED_DRAFT','APPROVED_LOCK','APPROVED_RECEIPT'):
            with patch.object(stage,key,None),self.assertRaises(ValueError):stage.review('501707159','0'*64)
        with patch.object(stage,'APPROVED_LOCK','0'*64),self.assertRaises(ValueError):stage.review(stage.APPROVED_DRAFT,stage.APPROVED_RECEIPT)
    def test_prior_four_catalogs_and_all_assets(self):
        self.assertEqual(len(self.b),4);self.assertEqual(len(p.pins(self.pre)),200)
        self.assertEqual(len(p.image_inputs(self.pre,self.h)),194)
        for c in self.b.values():self.assertEqual(len(c['plugins']),95)
    def test_append_preserves_every_existing_entry(self):
        now=int(time.time());got=p.planned(self.b,self.h,self.template,'1'*40,now)
        for (a,s),c in got.items():
            old=self.b[a,s];self.assertEqual(c['plugins'][:95],old['plugins']);self.assertEqual(len(c['plugins']),96)
            e=c['plugins'][-1];self.assertEqual(e['id'],p.ID)
            self.assertEqual(e['image_id'],self.h['images'][a]['manifest_id' if s=='containerd' else 'image_id'])
            self.assertTrue(e['env_user']['POWERWALL_GATEWAY_CA_B64']['secret']);self.assertEqual(e['source_commit'],p.SOURCE)
            self.assertEqual(next(x for x in c['plugins'] if x['id']=='modbus'),next(x for x in old['plugins'] if x['id']=='modbus'))
    def test_candidate_archive_overlap_rejected(self):
        bad=copy.deepcopy(self.h);bad['images']['amd64']['release_asset']='modbus-image-linux-amd64.tar'
        with self.assertRaises(ValueError):p.image_inputs(self.pre,bad)
    def test_wrong_publication_revision_or_time_rejected(self):
        with self.assertRaises(ValueError):p.planned(self.b,self.h,self.template,'bad',int(time.time()))
        with self.assertRaises(ValueError):p.planned(self.b,self.h,self.template,'1'*40,0)
    def test_manifest_copy_schema_and_scope(self):
        self.assertEqual(self.m['image'],p.INDEX);self.assertEqual(self.m['documentation_url'],f'https://github.com/{p.REPO}/blob/{p.SOURCE}/README.md')
        self.assertNotIn('status',self.m);self.assertIsNone(self.pre['pending']['official_release_tag'])
    def test_optional_P011_blocked_without_actual_review(self):
        self.assertIsNone(p.optional_p011({}))
        with self.assertRaises(ValueError):p.optional_p011({'p011_prelock_sha256':'a'*64})
    def test_optional_second_append_shape_without_actual_release(self):
        # Pure synthetic in-memory composition only, not a P011 review or pin.
        h=copy.deepcopy(self.h);h['id']=p.P011_ID;h['source_commit']='2'*40
        t=copy.deepcopy(self.template);t['id']=p.P011_ID;t['env_user']={'RSCP_ALLOWED_CIDRS':{'required':True,'secret':False}}
        t['platform']['service_identifier']=p.P011_ID;t['platform']['network_alias']=p.P011_ID
        for a in p.ARCHES:h['images'][a]['release_asset']=p.plugin_bundle._release_image_name(p.P011_ID,a)
        extra={'handoff':h,'template':t}
        got=p.planned(self.b,self.h,self.template,'1'*40,int(time.time()),extra)
        self.assertEqual(len(p.image_inputs(self.pre,self.h,extra)),196)
        for key,c in got.items():
            self.assertEqual(c['plugins'][:95],self.b[key]['plugins'])
            self.assertEqual([e['id'] for e in c['plugins'][95:]],[p.ID,p.P011_ID])
            self.assertEqual(len(c['plugins']),97)
    def test_actual_reviewed_second_prelock_and_combined_counts(self):
        extra=p.optional_p011({'p011_prelock_sha256':p.P011_PRELOCK_SHA})
        self.assertEqual(extra['handoff']['source_commit'],p.P011_SOURCE)
        self.assertEqual(extra['prelock']['candidate']['original_build_failure']['conclusion'],'failure')
        inputs=p.image_inputs(self.pre,self.h,extra)
        self.assertEqual(len(inputs),196)
        self.assertEqual(len(p.chosen(self.h,extra)),4)
        got=p.planned(self.b,self.h,self.template,'1'*40,int(time.time()),extra)
        for key,c in got.items():
            self.assertEqual(c['plugins'][:95],self.b[key]['plugins'])
            self.assertEqual([e['id'] for e in c['plugins'][95:]],[p.ID,p.P011_ID])
            self.assertEqual(len(c['plugins']),97)
            self.assertEqual(c['plugins'][-1]['source_commit'],p.P011_SOURCE)
    def test_actual_v112_signed_default_exact_transform(self):
        extra=p.optional_p011({'p011_prelock_sha256':p.P011_PRELOCK_SHA})
        # Actual official signer bytes, not generated/signed by this test.
        out=p.ROOT/'tools/testdata/tp819-v112/plugins/connectors'
        p.verify_output(out,self.b,self.h,self.template,'c32e345158782c95eb8b376a9e9e23c24f2bba13',self.trust,extra)
        got={(a,s):p.plugin_catalog.load_verified(out/p.prior.catalog_name(a,s),self.trust) for a in p.ARCHES for s in p.STORES}
        self.assertEqual(len(got),4)
        for key,c in got.items():
            self.assertEqual(c['plugins'][:95],self.b[key]['plugins'])
            self.assertEqual([e['id'] for e in c['plugins'][95:]],[p.ID,p.P011_ID])
    def test_private_draft_candidate_ids(self):
        pins={n:{**v,'asset_id':i+1,'state':'uploaded'} for i,(n,v) in enumerate(p.chosen(self.h).items())}
        remote={n:{'id':v['asset_id'],'digest':'sha256:'+v['sha256'],'size':v['size'],'state':'uploaded'} for n,v in pins.items()}
        stage.candidate_ids(remote,pins)
        remote[next(iter(remote))]['id']=999
        with self.assertRaises(ValueError):stage.candidate_ids(remote,pins)
if __name__=='__main__':unittest.main()
