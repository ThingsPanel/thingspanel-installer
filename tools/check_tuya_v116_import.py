"""CI verifies exact Docker-load config and executable without starting either device image."""
import argparse,hashlib,json,subprocess,tempfile
from pathlib import Path
import plan_tuya_v116 as plan
from build_connector_catalog import require
def cmd(*args):return subprocess.check_output(args,text=True,stderr=subprocess.STDOUT).strip()
def main():
 p=argparse.ArgumentParser();p.add_argument('--images',type=Path,required=True);a=p.parse_args();x=plan.lock();rows=[]
 for arch,pin in x['candidate']['images'].items():
  image=a.images/pin['release_asset'];plan.archive(image,arch,x);cmd('docker','load','--input',str(image))
  i=json.loads(cmd('docker','image','inspect',pin['image_id']))[0]
  require(i['Id']==pin['image_id'] and i['Architecture']==arch and i['Os']=='linux' and i['Config']['User']=='65534:65534','raw import identity drift')
  cid=None
  try:
   cid=cmd('docker','create','--platform','linux/'+arch,'--network','none','--read-only','--user','65534:65534',pin['image_id'])
   with tempfile.TemporaryDirectory() as td:
    f=Path(td)/'app';cmd('docker','cp',cid+':/app',str(f));require('sha256:'+hashlib.sha256(f.read_bytes()).hexdigest()==pin['app_sha256'],'imported exact app drift')
   rows.append({'arch':arch,'image_id':pin['image_id'],'app_sha256':pin['app_sha256'],'created_never_started':True,'raw_import':'pass'})
  finally:
   if cid:subprocess.run(['docker','rm',cid],check=True,stdout=subprocess.DEVNULL)
 Path('tuya-v116-import-proof.json').write_text(json.dumps({'raw_import_only':True,'architectures':rows},indent=2)+'\n');print('PASS exact two raw archive imports/UID/app; containers never started')
if __name__=='__main__':main()
