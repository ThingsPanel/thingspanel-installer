"""Exact review-only launcher for an isolated localhost companion.
No root, policy edits, unconfined fallback, arbitrary exec, or host network bind.
The operator provisions role-specific private config/files outside the code tree.
This is not a supported installer or a substitute for separate host service UIDs.
"""
import os,stat,sys,shutil,subprocess,json,argparse
from pathlib import Path
from review_runtime import private_file

BASE=Path(__file__).resolve().parent
BWRAP=Path('/usr/bin/bwrap')
ROLE_FIELDS={'broker':{'tenant','scopes','upstream_origin','upstream_ca','upstream_key_file','capability_file','client_pin','tls_ca','tls_cert','tls_key','ipc_port'},'bridge':{'tenant','bridge_id','bindings','state_directory','state_key_file','capability_file','server_pin','tls_ca','tls_cert','tls_key','ipc_port','hap_port','enrollment_code_file'}}

def regular(path,private=False):
    p=Path(path)
    if not p.is_absolute() or p.resolve()!=p or not p.is_file() or p.is_symlink():raise ValueError('absolute regular file required')
    if private:private_file(p)
    return p

def command(role,config_path):
    if os.getuid()==0 or role not in ROLE_FIELDS:raise ValueError('nonroot explicit role required')
    if not BWRAP.is_file():raise RuntimeError('required sandbox launcher unavailable')
    # No configurable mount of /, /etc, workspaces, or other role files.
    conf_path=regular(config_path,True);conf=json.loads(private_file(conf_path))
    if type(conf) is not dict or set(conf)!=ROLE_FIELDS[role]:raise ValueError('invalid role config')
    uid='65533' if role=='broker' else '65534'
    opts=[str(BWRAP),'--unshare-user','--uid',uid,'--gid',uid,'--unshare-pid','--unshare-ipc','--die-with-parent','--cap-drop','ALL','--proc','/proc','--dev','/dev','--tmpfs','/tmp']
    # Minimal runtime tree, pinned interpreter environment, code read-only.
    runtime=[Path(v) for v in ('/usr','/bin','/lib','/lib64') if Path(v).exists()]
    python_base=Path(sys.base_prefix).resolve();venv=Path(sys.prefix).resolve()
    for p in (python_base,venv,BASE):
        if not any(p.is_relative_to(x) for x in runtime):runtime.append(p)
    for p in runtime:opts+=['--ro-bind',str(p),str(p)]
    for n in ('/etc/hosts','/etc/resolv.conf','/etc/nsswitch.conf'):
        if Path(n).is_file():opts+=['--ro-bind',n,n]
    public=['tls_ca','tls_cert']+(['upstream_ca'] if role=='broker' else [])
    private=['tls_key','capability_file']+(['upstream_key_file'] if role=='broker' else ['state_key_file'])
    if role=='bridge' and conf['enrollment_code_file'] is not None:private.append('enrollment_code_file')
    files=[conf_path]+[regular(conf[k],k in private) for k in public+private]
    if len(set(files))!=len(files):raise ValueError('separate role input files required')
    # Secret/config files must not be under any mounted dependency/source tree.
    if any(f.is_relative_to(p) for f in files for p in runtime):raise ValueError('secrets outside runtime tree required')
    if role=='bridge':
        from secure_state import state_path
        st=Path(conf['state_directory']);state_path(st)
        if not st.is_absolute() or st.resolve()!=st or st.is_relative_to('/tmp') or any(st.is_relative_to(p) or p.is_relative_to(st) for p in runtime) or any(f.is_relative_to(st) for f in files):raise ValueError('separate persistent state required outside tmp/runtime')
        opts+=['--bind',str(st),str(st)]
    for p in files:opts+=['--ro-bind',str(p),str(p)]
    return opts+['--chdir',str(BASE),'--',sys.executable,'-I',str(BASE/'isolated_entry.py'),role,str(conf_path)]

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('role',choices=ROLE_FIELDS);p.add_argument('config');a=p.parse_args()
    try:
        cmd=command(a.role,a.config)
        os.execve(cmd[0],cmd,{'PATH':'/usr/bin:/bin','PYTHONUNBUFFERED':'1'})
    except Exception:
        print('isolated companion launch refused',file=sys.stderr);raise SystemExit(1)
