"""Build four UNSIGNED candidate catalogs. Sign only through maintainer-controlled existing release machinery."""
import argparse,copy,json,pathlib,re,sys,hashlib,time
root=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent))
import plugin_catalog,build_connector_catalog
baseline_commit='00befdbb85dbda98d061d66bd31707da8312c51b'
labels={'echonet-lite':'ECHONET Lite 智能电表与家庭空调（遥测）','broadlink-local':'Broadlink SP3S/RM4 mini 温湿度、瞬时功率与开关状态（只读）','meross-local':'Meross 局域网电压、电流与瞬时功率（只读）','mysensors-mqtt':'MySensors MQTT 遥测（只读）'}
def scope(pattern,description):
 return {'required':True,'secret':False,'pattern':pattern,'description':description}
# Syntactic constraints and user-visible operator policy; connector itself enforces exact private-IP allowlisting.
octet=r'(?:0|[1-9][0-9]?|1[0-9]{2}|2[0-4][0-9]|25[0-5])'
ip=r'(?:10\.'+octet+r'\.'+octet+r'\.'+octet+r'|172\.(?:1[6-9]|2[0-9]|3[01])\.'+octet+r'\.'+octet+r'|192\.168\.'+octet+r'\.'+octet+r')'
iplist=ip+'(?: *, *'+ip+')*'
prefix=r'[A-Za-z0-9_-]{1,64}(?:/[A-Za-z0-9_-]{1,64}){0,5}'
number=r'(?:0|[1-9][0-9]?|1[0-9]{2}|2[0-4][0-9]|25[0-4])'
ch=prefix+'/'+number+'-'+number
operator_scopes={
 'echonet-lite':{},
 'broadlink-local':{'BROADLINK_ALLOWED_IPS':scope(iplist,'Owner-approved exact private IPv4 device list; comma separated; UDP/80. Separate SP3S and RM4 mini 0x51DA access-point vouchers, RM4 must have original temperature/humidity sensor cable. No management/network infrastructure IPs; no IR/RF or switch control in this catalog.')},
 'meross-local':{'MEROSS_ALLOWED_IPS':scope(iplist,'Owner-approved exact private IPv4 device list; comma separated; HTTP/80. No management/network infrastructure IPs.')},
 'mysensors-mqtt':{'MQTT_SOURCE_BROKER':scope(r'(?:tcp|ssl)://[A-Za-z0-9.-]+:(?:[1-9][0-9]{0,3}|[1-5][0-9]{4}|6[0-4][0-9]{3}|65[0-4][0-9]{2}|655[0-2][0-9]|6553[0-5])','Operator-approved single dedicated source broker; tcp only on isolated private LAN; ssl with verified certificate for TLS. Do not use platform broker, management endpoints or shared credentials. No URL credentials/query/path.'),
                  'MQTT_SOURCE_ALLOWED_PREFIXES':scope(prefix+'(?: *, *'+prefix+')*','Exact authorized MQTT prefixes, not wildcard; comma-separated. Dedicated per-tenant ACL and isolated instance.'),
                  'MYSENSORS_ALLOWED_CHANNELS':scope(ch+'(?: *, *'+ch+')*','Exact prefix/node-child scopes with node/child range 0–254; comma separated. Every prefix must match an approved prefix.')}
}
def run(args):
 lock=json.loads((root/'expected-lock.json').read_text())
 assert set(lock)==set(labels)
 assert re.fullmatch('[a-f0-9]{40}',args.installer_commit)
 assert args.installer_commit!=baseline_commit, 'new immutable installer commit required'
 import subprocess
 installer_head=subprocess.check_output(['git','-C',str(root.parent.parent),'rev-parse','HEAD'],text=True).strip()
 assert installer_head==args.installer_commit, 'run from exact intended installer commit'
 assert re.fullmatch(r'plugin-connectors-v[0-9]+\.[0-9]+\.[0-9]+-review-only',args.release_tag), 'unsigned review tag required'
 assert args.version!='1.6.13'
 actual_version=tuple(map(int,args.version.split('.')));assert actual_version>(1,6,13)
 out=pathlib.Path(args.out).resolve();assert out != root.parent.parent and root.parent.parent not in out.parents, 'candidate output must be outside installer repository';out.mkdir(parents=True,exist_ok=True)
 assert not list(out.iterdir()), 'empty staging directory required'
 release=json.loads((root/'baseline'/'release.json').read_text());assert release['tag_name']=='plugin-connectors-v1.0.17' and release['target_commitish']==baseline_commit
 assets={a['name']:a for a in release['assets']}
 pins=json.loads((root/'baseline-pins.json').read_text());assert {k:{'size':v['size'],'sha256':v['digest'][7:]} for k,v in assets.items()}==pins['assets']
 assert not out.is_relative_to(pathlib.Path(args.existing_archives).resolve()), 'output cannot be nested in old release assets'
 from plugin_bundle import _release_image_name
 for arch in ('amd64','arm64'):
  for store in ('classic','containerd'):
   filename=f'catalog-linux-{arch}'+('-containerd' if store=='containerd' else '')+'.json'
   catalog=plugin_catalog.load_verified(root/'baseline'/filename,root/'baseline'/'trust-root.pem')
   assert (root.parent.parent/'plugins/connectors'/filename).read_bytes()==(root/'baseline'/filename).read_bytes(), 'tracked catalog changed'
   assert (root.parent.parent/'plugins/connectors'/(filename+'.sig')).read_bytes()==(root/'baseline'/(filename+'.sig')).read_bytes(), 'tracked catalog signature changed'
   assert catalog['release_tag']=='plugin-connectors-v1.0.17' and catalog['version']=='1.6.13'
   old=copy.deepcopy(catalog['plugins']);assert len(old)==100 and not set(x['id'] for x in old)&set(lock)
   for e in old:
    name=_release_image_name(e['id'],arch);a=assets[name]
    assert a['digest']=='sha256:'+e['image_archive_sha256'] and (not e.get('image_archive_size') or a['size']==e['image_archive_size']), 'old asset metadata changed'
    # A new release tag must serve every original archive unmodified, not only the additions.
    old_file=pathlib.Path(args.existing_archives)/name
    assert old_file.is_file() and hashlib.file_digest(old_file.open('rb'),'sha256').hexdigest()==e['image_archive_sha256'], 'existing live archive missing/changed: '+name
   assert catalog['agent_sha256']==hashlib.sha256((root/'baseline'/f'tp-agent-linux-{arch}').read_bytes()).hexdigest()
   for name,pin in sorted(lock.items()):
    t=root/'source'/name/'plugin-catalog-entry.example.json'
    assert 'sha256:'+hashlib.sha256(t.read_bytes()).hexdigest()==pin['template_sha256']
    e=json.loads(t.read_text());assert e['id']==name and e['version']==pin['version']
    meta=build_connector_catalog.image_metadata(root/'archives'/f'{name}-image-linux-{arch}.tar',arch,name)
    expected=pin['architectures'][arch];assert all(expected[k]==v for k,v in meta.items())
    e.update(source_commit=pin['source_commit'],installer_commit=args.installer_commit,
     image_id=meta['image_id' if store=='classic' else 'manifest_id'],image_platform='linux/'+arch,
     image_archive_size=meta['image_archive_size'],image_archive_sha256=meta['image_archive_sha256'],
     delivery='on-demand',display_name=labels[name]+' ['+name+']',env_user=operator_scopes[name])
    # Only existing authoritative runtime env and one explicit disable flag, no per-device defaults or secrets.
    expected_env=[f'CONNECTOR_SERVICE_IDENTIFIER={name}',f'CONNECTOR_INSTANCE_ID={name}-1','THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883']
    if name=='broadlink-local':
     expected_env.append('BROADLINK_ENABLE_SWITCH_CONTROL=false')
     assert pin['catalog_commit'] and pin['source_commit'] != pin['catalog_commit']
    assert e['env']==expected_env
    if name=='echonet-lite': e['env'].append('ECHONET_MANAGED_CONTROL_TEST=false')
    e['env'].append('SERVICE_SYNC_INTERVAL=10s')
    e['platform']['network_alias']=name;e['platform']['service_plugin']['name']=e['display_name']
    assert e['identity']=={'token_env':'TP_PLUGIN_RUNTIME_TOKEN'}
    plugin_catalog.check_entry(e);catalog['plugins'].append(e)
   assert catalog['plugins'][:100]==old and len({e['id'] for e in catalog['plugins']})==104
   assert args.published_at>catalog['published_at'] and args.published_at<catalog['expires_at']
   catalog.update(version=args.version,release_tag=args.release_tag,published_at=args.published_at)
   plugin_catalog.validate_catalog_bundle(catalog)
   (out/filename).write_text(json.dumps(catalog,indent=2,sort_keys=True,ensure_ascii=False)+'\n')
   print(filename,'UNSIGNED candidate, 100 existing preserved, 4 additions')
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--installer-commit',required=True);p.add_argument('--release-tag',required=True);p.add_argument('--version',required=True)
 p.add_argument('--published-at',required=True,type=int);p.add_argument('--out',required=True);p.add_argument('--existing-archives',required=True)
 run(p.parse_args())
