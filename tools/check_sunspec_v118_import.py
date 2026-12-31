"""Verify imported native runtime app and 64 actual license files; never start containers."""
import argparse,hashlib,json,subprocess,tempfile
from pathlib import Path
import plan_sunspec_v118 as plan
from build_connector_catalog import require
def cmd(*args):return subprocess.check_output(args,text=True,stderr=subprocess.STDOUT).strip()
def sha(p):return 'sha256:'+hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--images',type=Path,required=True);a=p.parse_args();x=plan.lock();rows=[]
 driver=json.loads(cmd('docker','info','--format','{{json .DriverStatus}}'))
 snapshotter=['driver-type','io.containerd.snapshotter.v1'] in (driver or [])
 for arch,z in x['candidate']['images'].items():
  image=a.images/z['release_asset'];plan.archive(image,arch,x)
  cmd('docker','load','--input',str(image));i,=json.loads(cmd('docker','image','inspect',z['tag']))
  identity=z['manifest_id'] if snapshotter else z['image_id']
  require(i['Id']==identity and i['Architecture']==arch and i['Os']=='linux' and i['Config']['User']=='65534:65534' and i['Config']['Entrypoint']==['/app'] and i['RootFS']['Layers']==z['rootfs_diff_ids'],'exact raw import identity/base/UID drift')
  if snapshotter:
   require(i.get('Descriptor',{}).get('digest')==z['manifest_id'],'containerd native descriptor drift')
  cid=None
  try:
   cid=cmd('docker','create','--platform','linux/'+arch,'--network','none','--read-only','--user','65534:65534',z['tag'])
   with tempfile.TemporaryDirectory() as td:
    d=Path(td);app=d/'app';licenses=d/'licenses';cmd('docker','cp',cid+':/app',str(app));cmd('docker','cp',cid+':/licenses',str(licenses))
    require(sha(app)==z['app_sha256'],'imported exact app drift')
    files={}
    for f in licenses.rglob('*'):
     require(not f.is_symlink() and (f.is_file() or f.is_dir()),'imported license type drift')
     if f.is_file():files[f.relative_to(licenses).as_posix()]=sha(f)
    require(files==z['license_file_sha256'],'imported exact license files drift')
   rows.append({'arch':arch,'image_id':z['image_id'],'manifest_id':z['manifest_id'],'actual_runtime_id':identity,'store':'containerd' if snapshotter else 'classic','app_sha256':z['app_sha256'],'licenses':len(files),'created_never_started':True,'raw_import':'pass'})
  finally:
   if cid:subprocess.run(['docker','rm',cid],check=True,stdout=subprocess.DEVNULL)
 Path('sunspec-v118-import-proof.json').write_text(json.dumps({'raw_import_only':True,'architectures':rows},indent=2)+'\n')
 print('PASS exact native archives imported, both app/64 license trees, stopped containers never started')
if __name__=='__main__':main()
