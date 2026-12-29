"""Local unit tests only; synthetic pins exist only in test memory."""
import copy,json,pathlib,subprocess,tempfile,unittest
from unittest.mock import patch
import official_v112_p041 as h
import prepare_v112_p041 as prep

class Gates(unittest.TestCase):
    def good(self):
        x=h.archive_handoff()
        e=copy.deepcopy(x['template'])
        e.update(image_id=h.IMAGE,image_platform='linux/amd64',image_archive_sha256=h.ARCHIVE_SHA,image_archive_size=h.ARCHIVE_SIZE,source_commit=h.PACKAGE_SOURCE,installer_commit='a'*40)
        peer=copy.deepcopy(e)
        peer.update(id=h.OTHER,source_commit=h.OTHER_SOURCE,image_id=h.OTHER_IMAGE,image_archive_sha256=h.OTHER_ARCHIVE_SHA,image_archive_size=h.OTHER_ARCHIVE_SIZE)
        peer['platform'].update(network_alias=h.OTHER,service_identifier=h.OTHER)
        peer['platform']['service_plugin']['config']['sub_topic_prefix']='plugin/'+h.OTHER+'/'
        peer['env']=[v.replace(h.ID,h.OTHER) for v in e['env']]
        peer['env_user']={'RSCP_ALLOWED_CIDRS':copy.deepcopy(e['env_user']['POWERWALL_ALLOWED_CIDRS'])}
        return dict(state='PUBLIC_DEFAULT_VERIFIED',release_tag=h.RELEASE,version='1.6.8',agent_sha256=h.AGENT_SHA,
                    catalog_sha256='a'*64,sig_sha256='b'*64,retained_entries_sha256='c'*64,default_pages_commit='d'*40,
                    public_release_id=1,entries={h.ID:e,h.OTHER:peer})
    def test_hold_and_zero(self):
        with self.assertRaises(AssertionError):h.pinned(json.loads(h.PIN_PATH.read_text()))
        for k in ('catalog_sha256','sig_sha256','retained_entries_sha256','default_pages_commit'):
            x=self.good();x[k]='0'*len(x[k])
            with self.assertRaises(AssertionError):h.pinned(x)
    def test_exact_entry(self):
        x=self.good();self.assertEqual(h.pinned(x),x)
        for bad in (0,None,True):
            x=self.good();x['public_release_id']=bad
            with self.assertRaises(AssertionError):h.pinned(x)
        x=self.good();x['entries'][h.OTHER]['source_commit']='0'*40
        with self.assertRaises(AssertionError):h.pinned(x)
        for k,v in [('image_id','sha256:'+'0'*64),('delivery','preload'),('env',[]),('source_commit','0'*40),('image_archive_size',1)]:
            x=self.good();x['entries'][h.ID][k]=v
            with self.assertRaises(AssertionError):h.pinned(x)
        for key in ['POWERWALL_GATEWAY_CA_B64','POWERWALL_ALLOWED_CIDRS']:
            x=self.good();x['entries'][h.ID]['env_user'][key]['secret']=not x['entries'][h.ID]['env_user'][key]['secret']
            with self.assertRaises(AssertionError):h.pinned(x)
            x=self.good();x['entries'][h.ID]['env_user'][key]['default']='not permitted'
            with self.assertRaises(AssertionError):h.pinned(x)
    def test_clean_requires_exact_absence(self):
        def result(text,rc=1):return subprocess.CompletedProcess([],rc,'',text)
        for r in (result('daemon down'),result('No such image: '+h.IMAGE,0),result('No such image: another')):
            with patch.object(h.subprocess,'check_output',return_value=b'[]'),patch.object(h.subprocess,'run',return_value=r):
                with self.assertRaises(AssertionError):h.clean()
        with patch.object(h.subprocess,'check_output',return_value=b'[]'),patch.object(h.subprocess,'run',side_effect=[result('Error response from daemon: No such image: '+h.IMAGE),result('Error response from daemon: No such image: '+h.OTHER_IMAGE)]):h.clean()
        with patch.object(h.subprocess,'check_output',return_value=b'[]'),patch.object(h.subprocess,'run',side_effect=[result('No such image: '+h.IMAGE),result('No such image: another')]):
            with self.assertRaises(AssertionError):h.clean()
    def test_exact_source_and_unchanged_runtime(self):
        x=h.archive_handoff()['images']['amd64'];self.assertEqual(len(x['license_file_sha256']),23)
        self.assertEqual(x['image_archive_size'],h.ARCHIVE_SIZE)
        self.assertEqual(x['image_archive_sha256'],h.ARCHIVE_SHA)
        self.assertIn('simulator.go',prep.PINS);self.assertIn('readback.py',prep.PINS)
if __name__=='__main__':unittest.main()
