import time,secrets,json,tempfile,unittest,os
from pathlib import Path
from companion_runtime import arm
from test_process_runtime import private

class Driver:
    def __init__(self):self.state=type('State',(),{'paired':False,'pincode':b''})();self.count=0
    def open_fixture_enrollment(self,seconds):
        assert 0<seconds<=60;self.count+=1

class EnrollmentTest(unittest.TestCase):
    def test_single_use_durable_permit_recreate_and_expire(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);state=p/'state';state.mkdir(mode=0o700)
            payload={'nonce':secrets.token_hex(16),'expires_at':int(time.time())+90,'pin':'348-19-527'}
            pem=private(p/'permit',json.dumps(payload));d=Driver();arm(state,pem,d);self.assertEqual(d.count,1)
            d=Driver();arm(state,pem,d);self.assertEqual(d.count,0)
            self.assertEqual(len(list(state.iterdir())),1)
            old=dict(payload,nonce=secrets.token_hex(16),expires_at=int(time.time())-1);f=private(p/'old',json.dumps(old))
            with self.assertRaises(ValueError):arm(state,f,d)
            self.assertEqual(d.count,0)
if __name__=='__main__':unittest.main(verbosity=2)
