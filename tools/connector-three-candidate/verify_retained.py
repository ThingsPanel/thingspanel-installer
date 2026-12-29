"""Read-only public release archive verification. Never signs or uploads."""
import concurrent.futures,hashlib,json,pathlib,subprocess,time
root=pathlib.Path(__file__).resolve().parent
p=json.load(open(root/'baseline-pins.json'))
import argparse
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output-dir',required=True,type=pathlib.Path)
args=parser.parse_args()
d=args.output_dir.resolve();assert root.parent.parent not in d.parents and d!=root.parent.parent, 'output outside repository required';d.mkdir(parents=True,exist_ok=True)
def valid(f,a):
 return f.is_file() and f.stat().st_size==a['size'] and hashlib.file_digest(f.open('rb'),'sha256').hexdigest()==a['sha256']
def check(item):
 name,a=item;f=d/name
 if not valid(f,a):
  temp=f.with_suffix('.part')
  result=subprocess.run(['curl','-fsSL','--retry','3','--retry-all-errors','--retry-delay','2','--connect-timeout','15','--max-time','150',f'https://github.com/ThingsPanel/thingspanel-installer/releases/download/{p["tag"]}/{name}','-o',str(temp)],capture_output=True)
  if result.returncode or not valid(temp,a):
   temp.unlink(missing_ok=True);return {'name':name,'passed':False,'error':f'curl={result.returncode} or digest mismatch'}
  temp.replace(f)
 return {'name':name,'passed':True,'size':a['size'],'sha256':a['sha256']}
items=sorted((k,v) for k,v in p['assets'].items() if k.endswith('.tar'))
assert len(items)==194
results=[]
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
 for x in pool.map(check,items):
  print(x['name'],x['passed'],flush=True);results.append(x)
  (d/'retained-verification.json').write_text(json.dumps({'release':p['tag'],'commit':p['commit'],'verified_at':int(time.time()),'results':results},indent=2))
assert all(x['passed'] for x in results)
print('PASS: 194 exact retained archives',sum(x['size'] for x in results))
