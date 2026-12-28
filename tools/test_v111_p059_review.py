"""Local actual-fixture review tests only; no network/write/sign."""
import copy,json,os,pathlib,time,unittest,tempfile,shutil
import plan_v111_p059_review as p
import plan_v111_p059 as signer
class ExactHistoricalFixture(unittest.TestCase):
    """Always runs in normal repository CI; no external env/registry/archives."""
    @classmethod
    def setUpClass(cls):
        sys_path=os.sys.path
        sys_path.insert(0,str(p.HERE/'config/native'))
        import update
        cls.temp=tempfile.TemporaryDirectory()
        cls.trust=pathlib.Path(cls.temp.name)/'stock-root.pem'
        cls.trust.write_bytes(update.PLUGIN_TRUST_PEM)
        f=p.HERE/'tools/testdata/tp819-v110'
        cls.bdir=f/'plugins/connectors';cls.pdir=f/'p059'
        cls.assets=json.loads((cls.pdir/'actual-public-assets.json').read_text())
        cls.b,cls.i=p.load_exact_catalogs(cls.bdir,cls.trust,cls.assets)
        cls.h=json.loads((cls.pdir/'candidate-archive-handoff.json').read_text())
        cls.m=json.loads((cls.pdir/'manifest.ready-for-root-review.json').read_text())
        cls.raw=(cls.pdir/'source-template.raw.json').read_bytes()
        cls.review_raw=(cls.pdir/'catalog-template.review-only.json').read_bytes()
        cls.lock={'previous_assets':cls.assets} # pure fixture, never a signer baseline lock
        cls.now=cls.b['amd64','classic']['published_at']+1
    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()
    def transform(self,b=None,h=None,m=None,lock=None):
        return signer.plan_catalogs(lock if lock is not None else self.lock,b if b is not None else self.b,h if h is not None else self.h,m if m is not None else self.m,p.PREVIEW_REVISION,self.now)
    def test_actual_preceding_raw_gates_and_baseline_lock(self):
        baseline=p.HERE/'packaging/v111-p059-baseline-lock.json'
        l,b=signer.base(baseline,self.bdir,self.trust,p.digest(baseline))
        self.assertEqual(b,self.b);self.assertEqual(l['preceding_default_stock_gates'],signer.RAW_STOCK)
        self.assertEqual(l['previous_assets'],self.assets)
        out=signer.plan_catalogs(l,b,self.h,self.m,p.PREVIEW_REVISION,self.now)
        self.assertEqual(len(out),4)
        gates=copy.deepcopy(signer.RAW_STOCK);gates['P045']['artifact_sha256']='0'*64
        with self.assertRaises(ValueError):signer._stock_gates(gates)
    def test_genuine_signature_and_exact_candidate_transform(self):
        self.assertEqual(p.canonical(self.assets),p.PUBLIC_ASSETS_SEMANTIC)
        self.assertEqual(len(self.assets),200);self.assertEqual(len(self.i),192)
        p.verify_template_provenance(self.raw,self.review_raw,self.h)
        out=self.transform()
        self.assertEqual(len(out),4)
        self.assertEqual(len(signer.target_pins(self.h)),2)
        for (arch,store),c in out.items():
            old=self.b[arch,store]
            self.assertEqual([e for e in c['plugins'] if e['id']!=p.ID],[e for e in old['plugins'] if e['id']!=p.ID])
            self.assertEqual(len(c['plugins']),95);self.assertEqual(c['expires_at'],old['expires_at'])
            e=next(e for e in c['plugins'] if e['id']==p.ID);img=self.h['images'][arch]
            self.assertEqual(e['image_id'],img['image_id' if store=='classic' else 'manifest_id'])
            self.assertEqual(e['image_archive_sha256'],img['image_archive_sha256'])
            self.assertEqual(e['source_commit'],p.SOURCE);self.assertEqual(e['installer_commit'],p.PREVIEW_REVISION)
    def test_raw_and_canonical_template_provenance(self):
        p.verify_template_provenance(self.raw,self.review_raw,self.h)
        with self.assertRaises(ValueError):p.verify_template_provenance(self.raw+b' ',self.review_raw,self.h)
        with self.assertRaises(ValueError):p.verify_template_provenance(self.raw,self.review_raw+b' ',self.h)
        h=copy.deepcopy(self.h);h['template']['env'][-1]='SERVICE_SYNC_INTERVAL=5s'
        with self.assertRaises(ValueError):p.verify_template_provenance(self.raw,self.review_raw,h)
    def test_mutated_retained_metadata_or_entry_denied(self):
        l=copy.deepcopy(self.lock);l['previous_assets']['tp-agent-linux-amd64']['asset_id']+=1
        with self.assertRaises(ValueError):self.transform(lock=l)
        b=copy.deepcopy(self.b);b['arm64','containerd']['plugins'][0]['version']='99.0.0'
        with self.assertRaises(ValueError):self.transform(b=b)
    def test_wrong_candidate_or_manifest_denied(self):
        h=copy.deepcopy(self.h);h['images']['arm64']['image_archive_sha256']='0'*64
        with self.assertRaises(ValueError):self.transform(h=h)
        m=copy.deepcopy(self.m);m['license']='Proprietary'
        with self.assertRaises(ValueError):self.transform(m=m)
    def test_runtime_contract_direct_negative(self):
        old=next(e for e in self.b['amd64','classic']['plugins'] if e['id']==p.ID)
        for mutation in (lambda t:t['env'].__setitem__(-1,'SERVICE_SYNC_INTERVAL=5s'),lambda t:t['env_user'][p.CIDR].update(default='0.0.0.0/0'),lambda t:t['platform'].update(binding='other')):
            t=copy.deepcopy(self.h['template']);mutation(t)
            with self.assertRaises(ValueError):p.runtime_contract(old,t)
    def test_actual_signature_tamper_denied(self):
        with tempfile.TemporaryDirectory() as td:
            d=pathlib.Path(td)/'base';shutil.copytree(self.bdir,d)
            f=d/'catalog-linux-arm64.json.sig';b=f.read_bytes();f.write_bytes(bytes([b[0]^1])+b[1:])
            with self.assertRaises(ValueError):p.load_exact_catalogs(d,self.trust,self.assets)
    def test_missing_real_lock_and_raw_gate_denied(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises((ValueError,OSError)):signer.base(pathlib.Path(td)/'missing-lock.json',self.bdir,self.trust,'0'*64)
            with self.assertRaises(ValueError):signer.verify_inventory(self.lock,self.h,pathlib.Path(td))
        for gates in ({},{'P019':{}},{'P019':{},'P045':{}}):
            with self.assertRaises(ValueError):signer._stock_gates(gates)

class TestV111P059(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env=['TP819_V111_REVIEW_INPUTS','TP819_P059_SOURCE_REPO','TP819_P059_ARCHIVES']
        if not all(os.getenv(x) for x in env):raise unittest.SkipTest('exact authentic review inputs not provided')
        inputs,source,archives=(pathlib.Path(os.environ[x]) for x in env)
        cls.b,cls.i=p.load_review_baseline(inputs);cls.h=p.target(inputs,source,archives)
        cls.inputs=inputs;cls.source=source;cls.archives=archives
        cls.now=int(time.time())
    def plan(self,b=None,i=None,h=None,revision=p.PREVIEW_REVISION):
        return p.plan_catalogs(b if b is not None else self.b,i if i is not None else self.i,h if h is not None else self.h,revision,self.now)
    def test_exact_one_replacement(self):
        out,retained=self.plan()
        self.assertEqual(len(out),4);self.assertEqual(len(retained),190)
        for k,c in out.items():
            old=self.b[k]
            self.assertEqual([x for x in c['plugins'] if x['id']!=p.ID],[x for x in old['plugins'] if x['id']!=p.ID])
            self.assertEqual(len(c['plugins']),95)
            self.assertEqual(next(e for e in c['plugins'] if e['id']=='homematic-local')['version'],'1.0.2')
            self.assertEqual(next(e for e in c['plugins'] if e['id']=='shelly-local')['version'],'1.0.4')
            self.assertEqual(next(e for e in c['plugins'] if e['id']==p.ID)['version'],'1.0.2')
    def test_actual_pages_bytes_and_gate_mutation_fails(self):
        with tempfile.TemporaryDirectory() as td:
            x=pathlib.Path(td)/'inputs';shutil.copytree(self.inputs,x)
            f=x/'actual-v110-default-pages/catalog-linux-arm64.json.sig';b=f.read_bytes();f.write_bytes(bytes([b[0]^1])+b[1:])
            with self.assertRaises(Exception):p.load_review_baseline(x)
            f.write_bytes(b)
            f=x/'root-independent-v110-pages-gate.json';d=json.loads(f.read_text());d['pages_commit']='0'*40;f.write_text(json.dumps(d))
            with self.assertRaises(Exception):p.load_review_baseline(x)
    def test_mutated_baseline_fails(self):
        b=copy.deepcopy(self.b);b['amd64','classic']['plugins'][0]['version']='99.0.0'
        with self.assertRaises(Exception):self.plan(b=b)
    def test_mutated_retained_asset_fails(self):
        i=copy.deepcopy(self.i);next(iter(i.values()))['sha256']='0'*64
        with self.assertRaises(Exception):self.plan(i=i)
    def test_candidate_hash_and_runtime_drift_fail(self):
        h=copy.deepcopy(self.h);h['images']['arm64']['image_archive_sha256']='0'*64
        with self.assertRaises(Exception):self.plan(h=h)
        old=next(x for x in self.b['amd64','classic']['plugins'] if x['id']==p.ID)
        t=copy.deepcopy(self.h['template']);t['env_user']['WARP_ALLOWED_CIDRS']['default']='0.0.0.0/0'
        with self.assertRaises(Exception):p.runtime_contract(old,t)
        t=copy.deepcopy(self.h['template']);t['env'][-1]='SERVICE_SYNC_INTERVAL=5s'
        with self.assertRaises(Exception):p.runtime_contract(old,t)
    def test_source_merge_receipt_and_explicit_diff(self):
        d=json.loads((self.inputs/'postmerge-source-evidence.json').read_text())
        res=p.verify_source(self.source,d);self.assertEqual(len(res['exact_ci_diff']),14)
        d['parents'][1]=p.SOURCE
        with self.assertRaises(Exception):p.verify_source(self.source,d)
    def test_review_revision_and_hold(self):
        with self.assertRaises(Exception):self.plan(revision='0'*40)
        m=json.loads((p.HERE/'packaging/v111-p059-public-baseline-HOLD.json').read_text())
        self.assertEqual(m['state'],'HOLD_V111_ROOT_REVIEW_AND_DRAFT_APPROVAL')
        self.assertEqual(m['default_pages_commit'],p.PREVIEW_REVISION);self.assertEqual(m['default_pages_gate_sha256'],p.PAGES_RECEIPT)
        self.assertNotIn('draft_id',m);self.assertNotIn('root_review_receipt_sha256',m);self.assertEqual(m['preceding_raw_stock_gate_sha256'],signer.RAW_GATE_SHA)
if __name__=='__main__':unittest.main()
