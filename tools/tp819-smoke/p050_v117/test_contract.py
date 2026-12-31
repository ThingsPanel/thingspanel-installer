"""Offline test of the exact acceptance gates without importing hosted setup."""
import ast
import copy
import pathlib
import json
import importlib.util
import re
import unittest
from unittest.mock import Mock,call

TREE=ast.parse(pathlib.Path(__file__).with_name('acceptance.py').read_text())
TENANT='ab012345'
UID='aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
DETAIL={'tenant_id':TENANT,'id':UID,'authority':'TENANT_ADMIN','status':'N','email':'tp819-lab-tenant@example.invalid'}

def isolated(api):
    env={'re':re,'api':api}
    funcs=[n for n in TREE.body if isinstance(n,ast.FunctionDef) and n.name in ('tenant_identity','verify_persisted_probe')]
    assert len(funcs)==2
    exec(compile(ast.Module(body=funcs,type_ignores=[]),'acceptance.py','exec'),env)
    return env

class Contract(unittest.TestCase):
    def test_v120_retained_exact_pins(self):
        path=pathlib.Path(__file__).resolve().parent.parent/'lifecycle_v117'/'official_v117.py'
        spec=importlib.util.spec_from_file_location('signed_helper',path)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        pins=json.loads(helper.PIN_PATH.read_text());helper.pinned(pins)
        for key,value in [('release_tag','plugin-connectors-v1.0.17'),('version','1.6.13'),('catalog_sha256','0'*64),('sig_sha256','f'*64),('retained_entries_sha256','a'*64),('agent_sha256','b'*64)]:
            with self.subTest(key=key),self.assertRaises(AssertionError):helper.pinned({**pins,key:value})
        wrong=copy.deepcopy(pins);wrong['entry']['image_id']='sha256:'+'0'*64
        with self.assertRaises(AssertionError):helper.pinned(wrong)

    def test_server_authenticated_identity(self):
        api=Mock(side_effect=[TENANT,DETAIL]);opaque=object()
        self.assertEqual(isolated(api)['tenant_identity'](opaque),(TENANT,UID))
        self.assertEqual(api.call_args_list,[call('GET','/api/v1/user/tenant/id',opaque),call('GET','/api/v1/user/detail',opaque)])
    def test_bad_identity_rejected(self):
        for tid,detail in [(UID,DETAIL),('ab012346',DETAIL),(None,DETAIL),(TENANT,{**DETAIL,'authority':'SYS_ADMIN'}),(TENANT,{**DETAIL,'authority':'TENANT_USER'}),(TENANT,{**DETAIL,'email':'other@example.invalid'}),(TENANT,{**DETAIL,'status':'D'}),(TENANT,{**DETAIL,'id':TENANT})]:
            with self.subTest(tid=tid,detail=detail),self.assertRaises(AssertionError):
                isolated(Mock(side_effect=[tid,detail]))['tenant_identity'](object())
        with self.assertRaises(RuntimeError):isolated(Mock(side_effect=RuntimeError('denied')))['tenant_identity'](object())
    def test_exact_owner_and_probe(self):
        check=isolated(Mock())['verify_persisted_probe']
        args=(TENANT,'p','owner','{"config":1}','probe','{"config":2}')
        rows=[{'id':'owner','tenant_id':TENANT,'service_plugin_id':'p','voucher':args[3]},{'id':'probe','tenant_id':TENANT,'service_plugin_id':'p','voucher':args[5]}]
        check(rows,*args)
        for i in range(2):
            for k,v in [('voucher','{"config": 1}'),('tenant_id','ffffffff'),('service_plugin_id','foreign')]:
                wrong=copy.deepcopy(rows);wrong[i][k]=v
                with self.subTest(i=i,k=k),self.assertRaises(AssertionError):check(wrong,*args)
        for wrong in (rows[:1],rows[1:],rows+[rows[0]], [{**r,'tenant_id':'ffffffff'} for r in rows]):
            with self.assertRaises(AssertionError):check(wrong,*args)

if __name__=='__main__':unittest.main()
