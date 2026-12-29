"""Ephemeral CI only: exact raw image import + read-only UID65534 health; no live platform/device."""
import argparse,json,subprocess,hashlib,tempfile,time,urllib.request
from pathlib import Path
import plan_dali2_v115 as plan
from build_connector_catalog import require

def cmd(*args):return subprocess.check_output(args,text=True,stderr=subprocess.STDOUT).strip()
def main():
 p=argparse.ArgumentParser();p.add_argument('--images',type=Path,required=True);a=p.parse_args();x=plan.lock();rows=[]
 for arch,pin in x['candidate']['images'].items():
  image=a.images/pin['release_asset'];plan.archive(image,arch,x);cmd('docker','load','--input',str(image));info=json.loads(cmd('docker','image','inspect',pin['image_id']))[0];require(info['Id']==pin['image_id'] and info['Architecture']==arch,'actual imported config differs')
  name='dali2-v115-raw-'+arch;cid=None
  try:
   cid=cmd('docker','run','-d','--name',name,'--platform','linux/'+arch,'--user','65534:65534','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','128','-p','127.0.0.1::9001','-e','CONNECTOR_SERVICE_IDENTIFIER=dali2','-e','CONNECTOR_INSTANCE_ID=dali2-ci','-e','THINGSPANEL_BACKEND_URL=http://127.0.0.1:1','-e','TP_PLUGIN_RUNTIME_TOKEN=isolated-ci-placeholder',pin['image_id'])
   port=cmd('docker','port',cid,'9001/tcp').rsplit(':',1)[1];healthy=False
   for _ in range(40):
    try:
     with urllib.request.urlopen('http://127.0.0.1:'+port+'/health',timeout=2) as r:healthy=r.status==200
     if healthy:break
    except Exception:time.sleep(.5)
   require(healthy,'raw health failed: '+cmd('docker','logs',cid));inspect=json.loads(cmd('docker','inspect',cid))[0];require(inspect['Config']['User']=='65534:65534' and inspect['HostConfig']['ReadonlyRootfs'] is True and inspect['State']['Running'],'actual stock runtime policy drift')
   with tempfile.TemporaryDirectory() as td:
    path=Path(td)/'app';cmd('docker','cp',cid+':/app',str(path));require(hashlib.sha256(path.read_bytes()).hexdigest()==pin['binary_sha256'],'running exact binary differs')
   rows.append({'architecture':arch,'image_id':pin['image_id'],'raw_archive_imported':True,'readonly_health_passed':True,'actual_user':'65534:65534','binary_sha256':pin['binary_sha256']})
  finally:
   if cid:subprocess.run(['docker','rm','-f',cid],check=True,stdout=subprocess.DEVNULL)
 Path('dali2-v115-import-proof.json').write_text(json.dumps({'raw_packaging_check_only':True,'platform_binding_or_physical_hardware_claimed':False,'architectures':rows},indent=2)+'\n');print('PASS exact original Docker archives amd64/arm64; readonly UID65534 health; same binary bytes')
if __name__=='__main__':main()
