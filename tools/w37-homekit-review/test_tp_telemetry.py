import datetime,time,unittest
from bridge import Binding
from tp_telemetry import Point,mapped_snapshot,independent_readback
class RawStockShape(unittest.TestCase):
    def test_scope_freshness_and_control_readback(self):
        b=Binding(3,'tenant-a','dev-a','Lamp','light',True);now=time.time()
        points=[Point('power','on'),Point('level','brightness','%')]
        def row(key,value,t=now-2,**x):
            return dict(tenant_id='tenant-a',device_id='dev-a',key=key,value=value,ts=datetime.datetime.fromtimestamp(t,datetime.timezone.utc).isoformat(),**x)
        good=[row('power',False),row('level',42,unit='%')]
        fields,old=mapped_snapshot(good,binding=b,points=points,now=now)
        self.assertEqual(fields,{'on':False,'brightness':42})
        denied=[good+[row('power',False)], [good[0],dict(good[1],tenant_id='tenant-b')], [good[0],dict(good[1],device_id='dev-b')], [good[0],dict(good[1],unit='raw')], [good[0],row('level',42,now-31,unit='%')], [good[0],row('level',42,now+1,unit='%')], [good[0],row('level',101,unit='%')], [good[0],dict(good[1],ts='2026-12-29T12:00:00')], [good[0]], [row('power',1),good[1]]]
        for bad in denied:
            with self.assertRaises((ValueError,PermissionError)):mapped_snapshot(bad,binding=b,points=points,now=now)
        with self.assertRaises(ValueError):independent_readback(good,binding=b,points=points,previous_times=old,field='brightness',wanted=42,issued_at=now-1,now=now)
        new=[good[0],row('level',50,now-.5,unit='%')]
        self.assertEqual(independent_readback(new,binding=b,points=points,previous_times=old,field='brightness',wanted=50,issued_at=now-1,now=now)[0]['brightness'],50)
        with self.assertRaises(ValueError):independent_readback(new,binding=b,points=points,previous_times=old,field='brightness',wanted=99,issued_at=now-1,now=now)
if __name__=='__main__':unittest.main(verbosity=2)
