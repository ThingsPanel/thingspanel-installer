"""Offline receipt identity regression, no service invocation or database."""
import unittest
from receipt_probe import matching,ident
class ReceiptIdentityTests(unittest.TestCase):
    def test_matching_exact_receipt(self):
        s={'operation':'1','device':'2','users':{'owner':{'tenant':'3'}}}
        body={'data':{'id':'1','resourceId':'2','tenantId':'3','kind':'device_export','state':'failed'}}
        self.assertTrue(matching(body,s)) # receipt readback not export completion
        for key in ('id','resourceId','tenantId','kind'):
            other={'data':dict(body['data'])};other['data'][key]='wrong'
            self.assertFalse(matching(other,s))
        self.assertFalse(matching({'code':404},s))
    def test_canonical_identifier(self):
        self.assertTrue(ident('12345678-1234-1234-1234-123456789abc'))
        self.assertFalse(ident('legacy-id'))
if __name__=='__main__':unittest.main()
