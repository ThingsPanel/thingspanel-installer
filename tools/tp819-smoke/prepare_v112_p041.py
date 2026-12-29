"""Generate stock DEFAULT P041 fixture from exact, accepted original source. No remote actions."""
import hashlib,pathlib,sys,subprocess
SOURCE='976550f125774836241118c436aae55b1ac1db43'
PINS={
 'run.sh':'f1b9c6b648e53b6e5d3b5a41dd2b62c7a40f91649141ef326a76261e0ca235d5',
 'lab_install_p041.py':'f11e53a7381d3caa02068b8dd882f468eeec403a96d39be2b6b3fdc05ab8e579',
 'p041_bind.py':'121a4a1cdab341c44a0676611b525cd10dab8390576eaadf2b27c64a4cc1e734',
 'readback.py':'2ca0674bf382d412bdc32390d24d68ebe6cca8587681ed77740e9d7186cbdf1f',
 'lab_api.py':'5a07cdf1d22612776cfbcb28ca341030c2087bb03c265829dacf0466ab228117',
 'prepare_stack.py':'0e762266d047c3550d9caf09333cd64fa7ff964d2f84d52f82344c9e3b3c9529',
 'activation_evidence.py':'1b5a2935ab43881d4c360365e62dd423395fd80f1fd28645286552aab86237e8',
 'install_evidence.py':'6b04e1d8b653e21238fd5fca798407c54ccc80cd9c3c4392138004b5b15d496c',
 'verify_running_policy.py':'8a5f196f8ff4c764d7d8f1bd57750f719a18efe32d7e5f93cdf5699d687a12e9',
 'simulator.go':'fd376e7e026a64ced4c3f13adafd468dd48b54b0a2d363bb5740540c64459a4a',
 'simulator_test.go':'fe5273314593c99d97bd3fd77a7771a2f34c8de4ae3864d2a97617b548feab0d'
}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def once(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b,1)
def generate(source,out):
    assert subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()==SOURCE
    ci=source/'ci/v1410'
    for n,d in PINS.items():assert sha(ci/n)==d,n
    install=(ci/'lab_install_p041.py').read_text()
    install=once(install,'from lab_api import *','from lab_api import *\nimport subprocess,re\ndef clean_target():\n    subprocess.run(["python3",os.environ["TP819_OFFICIAL_SMOKE_HELPER"],"clean"],check=True,stdout=subprocess.DEVNULL)')
    install=once(install,"assert entry['version']=='1.0.0' and not entry.get('installation')","assert entry['version']=='1.0.0' and not entry.get('installation')\nclean_target()\nprint('PASS official on-demand image absent before install',flush=True)")
    install=once(install,"assert row['state']=='pending_config' and row['generation']==0","assert row['state']=='pending_config' and row['generation']==0\nclean_target()\nprint('PASS official on-demand image absent with missing operator config',flush=True)")
    install=once(install,"assert 'HTTP 400' in str(exc) or 'returned code 400' in str(exc)","assert re.fullmatch(r'PUT /api/v1/plugin/installs/[A-Za-z0-9-]+/config: (?:HTTP 400(?:, code [A-Za-z0-9]+)?|returned code 400)',str(exc))")
    install=once(install,"    assert api('GET','/api/v1/plugin/installs/'+row['id'],admin)['state']=='pending_config'","    assert api('GET','/api/v1/plugin/installs/'+row['id'],admin)['state']=='pending_config'\n    clean_target()")
    install=once(install,"ca=(ROOT.parent/'private'/'operator-ca.b64').read_text()","print('PASS official on-demand image absent after forbidden operator configurations',flush=True)\nca=(ROOT.parent/'private'/'operator-ca.b64').read_text()")
    install=once(install,"assert row['version']=='1.0.0'","assert row['version']=='1.0.0' and row.get('health')=='ok'")
    (ci/'lab_install_official_p041.py').write_text(install)
    s=(ci/'run.sh').read_text()
    s=once(s,'REPO=$(pwd -P)','python3 "$TP819_OFFICIAL_SMOKE_HELPER" check-pins\nREPO=$(pwd -P)')
    s=once(s,'P041 exact packaged platform acceptance: Linux x86_64 GitHub-hosted Docker Engine, no registry/market publication, synthetic fixtures only','P041 official signed DEFAULT Pages raw production acceptance: Linux x86_64 disposable runner, synthetic fixtures only')
    # Keep exact stock start and synthetic TLS simulator; remove previous Agent
    # v102 download, manual immutable registry preload and private lab signing.
    a=s.index('STAGE=official-agent-verification');b=s.index('# Simulator has no exposed port;',a)
    s=s[:a]+'''step exact-clean-image-absent python3 "$TP819_OFFICIAL_SMOKE_HELPER" clean
'''+s[b:]
    a=s.index('step start-official-agent ');b=s.index('STAGE=actual-install',a)
    s=s[:a]+'''step start-official-agent python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate
grep -Fx 'PASS stock updater default Pages verified exact v112 signed catalog/signature/Agent; 97 entries, 95 retained, both on-demand images absent' "$BASE/private/start-official-agent.log" >> "$E"
'''+s[b:]
    s=once(s,'"$CI/lab_install_p041.py"','"$CI/lab_install_official_p041.py"')
    marker='python3 "$CI/install_evidence.py" "$BASE/private/install.log" >> "$E"'
    s=once(s,marker,marker+'''
grep -E '^PASS official on-demand image absent (before install|with missing operator config|after forbidden operator configurations)$' "$BASE/private/install.log" >> "$E" || true''')
    s=once(s,'step actual-image-policy python3 "$CI/verify_running_policy.py" "$IMAGE"','''step exact-production-running-policy python3 "$TP819_OFFICIAL_SMOKE_HELPER" running
grep -Fx 'PASS production image exact app bytes and 23 notices; no fixture CA mounts or system trust override (normal operator CA secret only)' "$BASE/private/exact-production-running-policy.log" >> "$E"
grep -Fx 'PASS exact on-demand signed v1.0.0 image and production environment, UID/GID, read-only rootfs, caps, no privilege, explicit fixture CIDR, 10s and health' "$BASE/private/exact-production-running-policy.log" >> "$E"
step exact-release-archive-byte-check python3 "$TP819_OFFICIAL_SMOKE_HELPER" archive
grep -Fx 'PASS exact public archive SHA256 7557e00aa912dd5bdd1a907015ec23b5a0095283295ebd26082fe10daa100787 size 6707200' "$BASE/private/exact-release-archive-byte-check.log" >> "$E"''')
    s=once(s,'PASS EXACT PACKAGED PLATFORM ACCEPTANCE (synthetic-device test); original candidate image with normal installed CA secret, no CA derivative; physical hardware and formal signed default release NOT tested','PASS P041 OFFICIAL SIGNED DEFAULT PAGES raw exact production 1.0.0 on-demand and four-role/two-tenant synthetic monitoring acceptance; ordinary installed CA secret, no CA derivative; physical hardware NOT tested')
    # No target registry pull or image preload, no lab catalog/signing.
    for forbidden in ('lab-only-key','lab-sign-catalog','--trust-root','docker pull','docker tag','docker load','docker build','P041_CANDIDATE_REF','SSL_CERT_FILE'):
        assert forbidden not in s,forbidden
    out.write_text(s)
if __name__=='__main__':generate(*map(pathlib.Path,sys.argv[1:]))
