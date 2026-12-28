"""Local pure pin/schema tests; no actual downloads, Docker or platform I/O."""
import copy
import json
import unittest
import official_v110_p045 as h


def fixture_pin():
    return {'state':'PUBLIC_DEFAULT_VERIFIED','release_tag':h.RELEASE,'version':'1.6.6',
            'agent_sha256':h.AGENT_SHA,'catalog_sha256':'a'*64,'sig_sha256':'b'*64,
            'retained_entries_sha256':'c'*64,'default_pages_commit':'d'*40,
            'entry':{'id':h.ID,'version':'1.0.4','source_commit':h.PACKAGE_SOURCE,
                     'delivery':'on-demand','image_id':h.IMAGE,'image_platform':'linux/amd64',
                     'image_archive_sha256':h.ARCHIVE_SHA,'image_archive_size':h.ARCHIVE_SIZE,
                     'entrypoint':'/app','args':[],'health':{'path':'/health','port':9001},
                     'platform':{'network_alias':h.ID,'service_identifier':h.ID,'service_plugin':{'config':{'sub_topic_prefix':'plugin/shelly-local/'}}},
                     'identity':{'token_env':'TP_PLUGIN_RUNTIME_TOKEN'},
                     'env':['CONNECTOR_SERVICE_IDENTIFIER=shelly-local','CONNECTOR_INSTANCE_ID=shelly-local-1','THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883','SERVICE_SYNC_INTERVAL=10s'],
                     'env_user':{'SHELLY_ALLOWED_CIDRS':{'required':True,'secret':False,'pattern':'fixture-only'}},
                     'installer_commit':'e'*40},
            'retained_v109_93_sha256':h.BASELINE_RETAINED_93_SHA,
            'peer_entry':{'id':h.PEER_ID,'version':'1.0.2','source_commit':h.PEER_SOURCE,'delivery':'on-demand','image_id':h.PEER_IMAGE,'image_platform':'linux/amd64','image_archive_sha256':h.PEER_ARCHIVE_SHA,'image_archive_size':h.PEER_ARCHIVE_SIZE,'platform':{'network_alias':h.PEER_ID,'service_identifier':h.PEER_ID},'installer_commit':'f'*40,'env_user':{'HOMEMATIC_ALLOWED_CIDRS':{'required':True,'secret':False,'pattern':'fixture-only'}}}}


class TestPins(unittest.TestCase):
    def test_pending_pins_fail_closed(self):
        pending=fixture_pin();pending['state']='HOLD_PENDING_PUBLIC_DEFAULT_PROOF';pending['catalog_sha256']=None
        with self.assertRaises(AssertionError): h.pinned(pending)

    def test_exact_known_contract_pure_fixture(self):
        p=fixture_pin();self.assertEqual(h.pinned(p),p)
        self.assertEqual(h.canonical([{'a':1,'b':2}]),h.canonical([{'b':2,'a':1}]))

    def test_reject_wrong_pins(self):
        for field,value in [('state','HOLD'),('release_tag','plugin-connectors-v1.0.7'),('version','1.6.3'),
                            ('agent_sha256','0'*64),('catalog_sha256','0'*64),('sig_sha256','bad'),
                            ('retained_entries_sha256','0'*64),('retained_v109_93_sha256','0'*64),('default_pages_commit','bad')]:
            p=fixture_pin();p[field]=value
            with self.subTest(field=field),self.assertRaises(AssertionError):h.pinned(p)

    def test_reject_wrong_entry(self):
        for field,value in [('source_commit','a'*40),('version','1.0.2'),('delivery','preload'),
                            ('image_id','sha256:'+'a'*64),('image_archive_sha256','a'*64),
                            ('image_archive_size',h.ARCHIVE_SIZE+1),('image_platform','linux/arm64'),
                            ('entrypoint','/bin/sh'),('installer_commit','bad')]:
            p=fixture_pin();p['entry'][field]=value
            with self.subTest(field=field),self.assertRaises(AssertionError):h.pinned(p)
        p=fixture_pin();p['entry']['env'][-1]='SERVICE_SYNC_INTERVAL=60s'
        with self.assertRaises(AssertionError):h.pinned(p)
        p=fixture_pin();p['entry']['env_user']['SHELLY_ALLOWED_CIDRS']['default']='0.0.0.0/0'
        with self.assertRaises(AssertionError):h.pinned(p)


    def test_peer_exact_identity_and_scope(self):
        for field,value in [('version','1.0.1'),('source_commit','a'*40),('image_id','sha256:'+'a'*64),('delivery','preload'),('image_archive_size',h.PEER_ARCHIVE_SIZE+1)]:
            p=fixture_pin();p['peer_entry'][field]=value
            with self.subTest(field=field),self.assertRaises(AssertionError):h.pinned(p)
        p=fixture_pin();p['peer_entry']['env_user']['HOMEMATIC_ALLOWED_CIDRS']['default']='::/0'
        with self.assertRaises(AssertionError):h.pinned(p)

if __name__=='__main__':unittest.main()
