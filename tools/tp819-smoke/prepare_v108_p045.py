"""Generate test-only official default Pages harness from exact successful P045 fixtures."""
import hashlib
import pathlib
import subprocess
import sys

SOURCE='aee6fb0e6558f5c0c557c2820f327cc8680dd121'
IMAGE='sha256:3c3a6472d44766896452d8c889a5bc5aa3753fe4c908e9c8ae7294741af85a56'
RUN_SHA='5ee77120a0e99f0153a248f37cb863db5481c6b72257d61f0abd3a5cac072701'
INSTALL_SHA='3d338cb019e7bf37e44f60b55d4b2b198caa8c6d20f092e5cf6fa0b9efb4252e'


def sha(data):return hashlib.sha256(data).hexdigest()


def replace_once(s,old,new):
    assert s.count(old)==1,old
    return s.replace(old,new)


def generate(source,out):
    assert subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()==SOURCE
    assert not subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip()
    ci=source/'ci/v1410'
    raw=(ci/'run.sh').read_bytes()
    assert sha(raw)==RUN_SHA
    for name,h in [('prepare_stack.py','0e762266d047c3550d9caf09333cd64fa7ff964d2f84d52f82344c9e3b3c9529'),
                   ('lab_api.py','de8cb4a693c536913d92a332a7acbc079bab0c71268f26bce13160f58f609099'),
                   ('verify_running_policy.py','37460e23dd2df864b8d6ad85417369dc58b95dfadea9726a399a94b0642dd8cd')]:
        assert sha((ci/name).read_bytes())==h
    iraw=(ci/'lab_install_p045.py').read_bytes();assert sha(iraw)==INSTALL_SHA
    install=iraw.decode()
    install=replace_once(install,'from lab_api import *','''from lab_api import *
import subprocess
def clean_target():
    subprocess.run(['python3',os.environ['TP819_OFFICIAL_SMOKE_HELPER'],'clean'],check=True)
''')
    install=replace_once(install,"entries=[c for c in catalog if c.get('id')=='shelly-local']","assert isinstance(catalog,list) and len(catalog)==len({c['id'] for c in catalog})\nbyid={c['id']:c for c in catalog}\nassert byid['http-adapter']['version']=='1.2.1' and byid['http-poll']['version']=='1.0.1'\nprint('PASS stock catalog API preserves HTTP adapter and HTTP poll',flush=True)\nentries=[c for c in catalog if c.get('id')=='shelly-local']")
    install=replace_once(install,"assert not entry.get('installation'),'fresh isolated run required'","""assert not entry.get('installation'),'fresh isolated run required'
clean_target()
print('PASS official on-demand image absent before install',flush=True)""")
    install=replace_once(install,"print('PASS missing CIDR stays pending_config without starting plugin')","""clean_target()
print('PASS official on-demand image absent with missing CIDR',flush=True)
print('PASS missing CIDR stays pending_config without starting plugin')""")
    install=replace_once(install,"    assert api('GET','/api/v1/plugin/installs/'+row['id'],admin).get('state')=='pending_config'","""    assert api('GET','/api/v1/plugin/installs/'+row['id'],admin).get('state')=='pending_config'
    clean_target()""")
    install=replace_once(install,"print('PASS invalid CIDR and IPv4/IPv6 /0 rejected by platform form')","""clean_target()
print('PASS official on-demand image absent after forbidden CIDRs',flush=True)
print('PASS invalid CIDR and IPv4/IPv6 /0 rejected by platform form')""")
    generated_install=ci/'lab_install_official_p045.py'
    assert not generated_install.exists()
    generated_install.write_text(install)
    s=raw.decode()
    s=replace_once(s,'P045/T030 candidate real platform acceptance: Linux x86_64 GitHub-hosted Docker Engine, no registry/market publication, synthetic fixtures only','P045/T030 official signed v108 DEFAULT Pages stock acceptance: Linux x86_64 disposable runner, synthetic fixtures only')
    a=s.index('# Validate the exact official AMD64 Agent binary')
    b=s.index('# Simulator has no exposed port',a)
    s=s[:a]+'''# Stock updater downloads official default Pages with original trust.
# Target image must be absent; stock Agent fetches the signed on-demand archive.
IMAGE='''+"'"+IMAGE+"'"+'''
step exact-clean-image-absent python3 "$TP819_OFFICIAL_SMOKE_HELPER" clean
'''+s[b:]
    a=s.index('step start-official-agent ');b=s.index('\nSTAGE=actual-install',a)
    s=s[:a]+'''step start-official-agent python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate
grep -Fx 'PASS stock updater default Pages verified exact v108 signed catalog/signature/Agent; 95 entries, 94 retained, on-demand image absent' "$BASE/private/start-official-agent.log" >> "$E"
'''+s[b:]
    s=replace_once(s,'"$CI/lab_install_p045.py"','"$CI/lab_install_official_p045.py"')
    needle='python3 "$CI/install_evidence.py" "$BASE/private/install.log" >> "$E"'
    s=replace_once(s,needle,needle+'''
grep -E '^PASS official on-demand image absent (before install|with missing CIDR|after forbidden CIDRs)$|^PASS stock catalog API preserves HTTP adapter and HTTP poll$' "$BASE/private/install.log" >> "$E" || true''')
    needle="note 'PASS actual Agent activated exact tested candidate image, UID/GID, read-only rootfs, caps, explicit CIDR, official 10s binding reconciliation environment'"
    s=replace_once(s,needle,'''step exact-production-running-policy python3 "$TP819_OFFICIAL_SMOKE_HELPER" running
grep -Fx 'PASS exact on-demand signed v1.0.3 image and production environment, UID/GID, read-only rootfs, caps, no privilege, explicit fixture CIDR, 10s and health' "$BASE/private/exact-production-running-policy.log" >> "$E"
step exact-release-archive-byte-check python3 "$TP819_OFFICIAL_SMOKE_HELPER" archive
grep -Fx 'PASS exact public archive SHA256 9a599605e27afc84527b8afed1907d2f860ea82be6b9de8ef99fd2a435dfbac0 size 6768640' "$BASE/private/exact-release-archive-byte-check.log" >> "$E"''')
    s=replace_once(s,"note 'PASS PLATFORM ACCEPTANCE (synthetic-device monitoring and scoped switch control; T030 passive input states/events durable real persistence only); physical hardware and formal release NOT tested'",
'''note 'PASS OFFICIAL SIGNED P045 1.0.3 DEFAULT PAGES on-demand install and full 11 monitor + 4 relay + T030 native stored synthetic events acceptance; physical hardware and tenant event history UI/API NOT tested/provided' ''')
    # Exact accepted fixture/control/event/unbind scripts and allowlists remain.
    for forbidden in ('lab-only-key','lab-signing-key','lab-sign-catalog','--trust-root','TP819_CANDIDATE_REF','docker pull','docker tag','build-local-image','docker build'):
        assert forbidden not in s,forbidden
    for marker in ('"$CI/p045_bind.py"','"$CI/readback.py" --baseline-only','"$CI/control_readback.py"','"$CI/input_event_readback.py"','"$CI/readback.py" --unbind-only'):
        assert s.count(marker)==1
    out.write_text(s)


if __name__=='__main__':
    source,out=map(pathlib.Path,sys.argv[1:])
    generate(source,out)
