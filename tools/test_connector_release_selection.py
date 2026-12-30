"""Offline tests against the actual stock v117 signed catalog; no real network."""
import hashlib,importlib.util,os,pathlib,stat,sys,tempfile,time,unittest
from unittest.mock import patch
import connector_bundle as bundle
import connector_release_selection as selector
import plugin_catalog
P=pathlib.Path;ROOT=P(__file__).resolve().parents[1]
# Immutable predecessor snapshot retained in the already tracked v118 review.
# Never make old-version tests depend on the mutable current default.
V117_FIXTURE=ROOT/'packaging/sunspec-v118-production'
spec=importlib.util.spec_from_file_location('selector_stock_updater',ROOT/'config/native/update.py')
up=importlib.util.module_from_spec(spec);sys.modules[spec.name]=up;spec.loader.exec_module(up)
SHA=lambda raw:hashlib.sha256(raw).hexdigest()
class ReleaseTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=P(self.tmp.name);self.parent=self.root/'review';self.parent.mkdir()
  self.key=self.root/'key.pem';self.key.write_bytes(up.PLUGIN_TRUST_PEM)
  self.cat_name='catalog-linux-amd64.json';f=V117_FIXTURE/self.cat_name
  self.cat=f.read_bytes();self.sig=P(str(f)+'.sig').read_bytes();self.calls=[]
  self.assertEqual(SHA(self.cat),'5adade0b617b27be1d1a10c71c1c07cb7a2a6d842817d20c5b9ba4617e4c4f29')
  self.assets={self.cat_name:self.cat,self.cat_name+'.sig':self.sig}
  self.kw={'target_platform':'linux/amd64','release_tag':'plugin-connectors-v1.0.17','plugin_id':'sunspec','version':'1.0.0','expected_catalog_sha256':SHA(self.cat),'trust_root':self.key,'stage_parent':self.parent,'downloader':self.fetch}
  # Each real catalog expires on its own schedule; historical validity is
  # evaluated at a time strictly inside the signed envelope for deterministic tests.
  import json
  d=json.loads(self.cat);self.when=d['published_at']+1
  self.addCleanup(patch.stopall)
  patch.object(time,'time',return_value=self.when).start()
 def fetch(self,url,path,limit):
  self.calls.append(url)
  name=url.rsplit('/',1)[1]
  if name not in self.assets:raise selector.PluginBundleError('fixture asset missing')
  payload=self.assets[name];self.assertLessEqual(len(payload),limit);path.write_bytes(payload)
 def call(self,**kw):return selector.select_connector_release(**(self.kw|kw))
 def deny(self,match,**kw):
  with self.assertRaisesRegex(selector.PluginBundleError,match):self.call(**kw)
  self.assertEqual(list(self.parent.iterdir()),[])
 def test_default_helper_bytes_unchanged(self):
  for path,sha in up.PLUGIN_HELPER_PROFILES[0].items():
   self.assertEqual(SHA((ROOT/path).read_bytes()),sha)
 def test_actual_signed_old_catalog_and_archive(self):
  # Historical real archive is not committed to a new repository. Inject the
  # known exact archive downloaded by its separately authorized maintainer.
  archive=os.environ.get('SUNSPEC_LOCAL_OLD_ARCHIVE')
  if not archive:self.skipTest('provide verified public v117 archive for local integration test')
  raw=P(archive).read_bytes();self.assertEqual(len(raw),3389440)
  self.assertEqual(SHA(raw),'aba1b325e4eb520d13ca5dc1b38bd4b99eb2f697c0c38a3c29fbd6c0f4012aee')
  self.assets['sunspec-image-linux-amd64.tar']=raw
  result=self.call()
  self.assertIsInstance(result,selector.VerifiedConnectorRelease);self.assertFalse(hasattr(result,'agent_path'));self.assertFalse(hasattr(result,'stage_dir'))
  self.assertEqual(result.image_id,'sha256:7a2432738a10c642fbe428c5887f5c89a6f07b19212603f94a42be3bda88a78b')
  self.assertEqual(result.archive_path.read_bytes(),raw)
  self.assertEqual({p.name for p in result.review_dir.iterdir()},{self.cat_name,self.cat_name+'.sig','sunspec-image-linux-amd64.tar'})
  self.assertEqual(stat.S_IMODE(result.review_dir.stat().st_mode),0o700)
  self.assertTrue(all(stat.S_IMODE(p.stat().st_mode)==0o600 for p in result.review_dir.iterdir()))
  prefix=bundle.DEFAULT_RELEASE_BASE_URL+'/plugin-connectors-v1.0.17/'
  self.assertEqual(self.calls,[prefix+self.cat_name,prefix+self.cat_name+'.sig',prefix+'sunspec-image-linux-amd64.tar'])
 def test_actual_containerd_catalog_and_same_archive(self):
  archive=os.environ.get('SUNSPEC_LOCAL_OLD_ARCHIVE')
  if not archive:self.skipTest('provide verified public v117 archive for local integration test')
  name='catalog-linux-amd64-containerd.json';f=V117_FIXTURE/name
  raw=f.read_bytes();sig=P(str(f)+'.sig').read_bytes()
  self.assertEqual(SHA(raw),'244d83c9a9099be382ce95acef1c9a6af29f1b74178102d6bbb46568985225b1')
  self.assets={name:raw,name+'.sig':sig,'sunspec-image-linux-amd64.tar':P(archive).read_bytes()}
  result=self.call(expected_catalog_sha256=SHA(raw),containerd=True)
  self.assertEqual(result.image_store,'containerd')
  self.assertEqual(result.image_id,'sha256:2ffd403f0e94ca26d6be5429f56c45c28dd29a009ba609d27fcbfc70b6d8d12a')
  self.assertEqual(len(self.calls),3)
 def test_missing_signed_catalog(self):
  self.assets.clear();self.deny('fixture asset missing');self.assertEqual(len(self.calls),1)
 def test_missing_or_wrong_signed_version_id(self):
  for kw in ({'version':'2.0.0'},{'plugin_id':'unknown-test'},{'plugin_id':'homeassistant','version':'1.0.0'}):
   self.calls.clear();self.deny('exact signed on-demand',**kw);self.assertEqual(len(self.calls),2)
 def test_wrong_release_tag(self):
  self.deny('signed release tag',release_tag='plugin-connectors-v1.0.18')
 def test_wrong_image_store(self):
  self.assets['catalog-linux-amd64-containerd.json']=self.cat;self.assets['catalog-linux-amd64-containerd.json.sig']=self.sig
  self.deny('image store',containerd=True);self.assertEqual(len(self.calls),2)
 def test_approved_catalog_hash_wrong(self):
  self.deny('approved signed catalog',expected_catalog_sha256='0'*64);self.assertEqual(len(self.calls),1)
 def test_invalid_signature(self):
  self.assets[self.cat_name+'.sig']=self.sig[:-1]+bytes([self.sig[-1]^1])
  self.deny('signature or schema',);self.assertEqual(len(self.calls),2)
 def test_expired_catalog(self):
  import json
  with patch.object(time,'time',return_value=json.loads(self.cat)['expires_at']+1):
   self.deny('signature or schema');self.assertEqual(len(self.calls),2)
 def test_missing_or_tampered_archive(self):
  self.deny('fixture asset missing')
  self.calls.clear();self.assets['sunspec-image-linux-amd64.tar']=b'wrong'
  self.deny('signed image size or digest');self.assertEqual(len(self.calls),3)
  self.calls.clear();self.assets['sunspec-image-linux-amd64.tar']=b'x'*3389440
  self.deny('signed image size or digest');self.assertEqual(len(self.calls),3)
 def test_unofficial_key_and_input_denied_pre_network(self):
  self.key.write_bytes(b'not the official key')
  self.deny('trust root pin');self.assertEqual(self.calls,[])
  self.key.write_bytes(up.PLUGIN_TRUST_PEM)
  for kw in ({'release_tag':'../latest'},{'release_tag':'https://example.com/x'},{'version':'latest'},{'plugin_id':'../../a'},{'target_platform':'linux/arm'},{'expected_catalog_sha256':'latest'}):
   self.deny('exact|unsupported',**kw)
  self.assertEqual(self.calls,[])
 def test_redirect_denied_before_follow(self):
  for url in ('https://example.com/x','http://github.com/x','https://user@github.com/x','https://github.com:8443/x'):
   with self.assertRaises(selector.PluginBundleError):
    selector._ReleaseRedirect().redirect_request(None,None,302,'',{},url)
  self.assertEqual(selector._trusted_asset_url('https://release-assets.githubusercontent.com/path?sig=xyz').hostname,'release-assets.githubusercontent.com')
if __name__=='__main__':unittest.main()
