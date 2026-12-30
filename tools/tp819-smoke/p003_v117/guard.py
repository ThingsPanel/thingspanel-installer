"""Read-only checks inside the exact synthetic container; no real upstream."""
import json,os,re,subprocess
project=os.environ['TP819_PROJECT']
assert re.fullmatch(r'tp819-ci-[0-9]+-[0-9]+',project)
assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('GITHUB_REPOSITORY')=='ThingsPanel/thingspanel-installer'
assert os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.getuid()==0
sim=project+'-simulator'
x=json.loads(subprocess.check_output(['docker','inspect',sim]))[0]
assert x['Name']=='/'+sim and x['State']['Running'] and set(x['NetworkSettings']['Networks'])=={project+'_thingspanel_network'}
assert x['NetworkSettings']['Networks'][project+'_thingspanel_network']['IPAddress']=='172.31.219.240'
for path,expected in [('/api.php?get=currentstate',200),('/api.php?get=currentstate&extra=1',403),('/api.php?get=currentstate&get=currentstate',403),('/other?get=currentstate',403)]:
    r=subprocess.run(['docker','exec',sim,'wget','-S','-O','/dev/null','http://127.0.0.1:18081'+path],capture_output=True,text=True,timeout=15)
    assert re.search(r'HTTP/1\.[01] '+str(expected)+r'\b',r.stderr), 'fixture response code mismatch'
    assert (r.returncode==0)==(expected==200)
print('PASS isolated fixture exact GET and denied alternate paths/queries',flush=True)
