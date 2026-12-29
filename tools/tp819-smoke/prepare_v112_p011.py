"""Prepare exact previously accepted P011 fixture for stock signed default test only."""
import hashlib,pathlib,sys,subprocess
SOURCE='b21aec942fcf79e230434d751dc51767570a8187'
PINS={
 'ci/v1410/run.sh':'1d91cd5544ecc97ca9659595b1e2240513b531ccba53cc57b7343fb6f8eb7e1d',
 'ci/v1410/lab_install_p011.py':'69a4162094e3e2b793876241521b769b41fa5855acbcedcbcb1c428cfeaaba08',
 'ci/v1410/runtime_contract.py':'0e3e834d66aabb397de638ae1d99149897156971ba0c42bd4763dfb50cc1a601',
 'ci/v1410/p011_bind.py':'a94c76ee08daff693c74ca0860c53354160d8d78aef2e1b9349547b824d60c0b',
 'ci/v1410/negative_discovery.py':'6a60e7eb49c9b76513d181f157df3b5809e14a993bb994613dbb851ded024316',
 'ci/v1410/readback.py':'527e42cbdcc18754c0df536e2e0d2758e17651d726f116344caf36f1046c1ebd',
 'ci/v1410/fixture_audit.py':'b987587f24084ae9a2eb05cd2aab5838a4fa98d369192973ebc43dfdadef0648',
 'ci/v1410/lab_api.py':'de8cb4a693c536913d92a332a7acbc079bab0c71268f26bce13160f58f609099',
 'ci/v1410/prepare_stack.py':'0e762266d047c3550d9caf09333cd64fa7ff964d2f84d52f82344c9e3b3c9529',
 'ci/v1410/activation_evidence.py':'87d7cb7c24cb2b31c5ffc376b6a848ac6a014bbfc1994844b0eefeff594c6a79',
 'ci/v1410/install_evidence.py':'c1963c0eb0b6308398b8cc39b1beb2014adb810e62ade1fc49ac0cdf8b617b6d',
 'cmd/labsim/main.go':'629e42cac63b5aa336d6af479c6f67a3943fea86f4a2f89119e8b28d9898fecd',
 'cmd/labsim/main_test.go':'93e974265d954de2b5850a1b2ba69bee1932623ae808f4018ba3be97ff9d3e3e',
 'go.mod':'e5c1760bcdb54f7543cfd7e7035bdf27f10062bf23c711727d214e690c8429b3',
 'go.sum':'73867b78ed82e65b30f1c506611fc18d544691dbd399e40a031ba9caf2ee5785'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def once(s,a,b):assert s.count(a)==1,a;return s.replace(a,b,1)
def generate(source,out):
 assert subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()==SOURCE
 for n,d in PINS.items():assert sha(source/n)==d,n
 ci=source/'ci/v1410';install=(ci/'lab_install_p011.py').read_text()
 install=once(install,'Original stock API install; local image prebuilt, no official download claim.','Original stock API install; actual default signed on-demand image.')
 install=once(install,'import subprocess\n','import subprocess,re\ndef clean_target():\n    subprocess.run(["python3",os.environ["TP819_OFFICIAL_SMOKE_HELPER"],"clean"],check=True,stdout=subprocess.DEVNULL)\n')
 install=once(install,"assert not entry.get('installation')","assert not entry.get('installation')\nclean_target()\nprint('PASS official on-demand image absent before install',flush=True)")
 install=once(install,'none_running()\npath=',"none_running()\nclean_target()\nprint('PASS official on-demand image absent with missing CIDR',flush=True)\npath=")
 install=once(install,"assert 'HTTP 400' in str(exc) or 'returned code 400' in str(exc)","assert re.fullmatch(r'PUT /api/v1/plugin/installs/[A-Za-z0-9-]+/config: (?:HTTP 400(?:, code [A-Za-z0-9]+)?|returned code 400)',str(exc))")
 install=once(install,"    none_running()\nprint('PASS missing and invalid CIDRs keep pending_config with no runtime')","    none_running()\n    clean_target()\nprint('PASS official on-demand image absent after forbidden CIDRs',flush=True)\nprint('PASS missing and invalid CIDRs keep pending_config with no runtime')")
 install=once(install,"os.environ['P011_LOCAL_IMAGE_ID']","os.environ['P011_EXPECTED_IMAGE_ID']")
 install=once(install,"assert row.get('version')=='1.0.0' and row.get('plugin_id')=='e3dc-rscp-local'", "assert row.get('version')=='1.0.0' and row.get('health')=='ok' and row.get('plugin_id')=='e3dc-rscp-local'")
 (ci/'lab_install_official_p011.py').write_text(install)
 s=(ci/'run.sh').read_text();s=once(s,'REPO=$(pwd -P)','python3 "$TP819_OFFICIAL_SMOKE_HELPER" check-pins\nREPO=$(pwd -P)')
 s=once(s,'P011 real platform acceptance: Linux x86_64 GitHub-hosted Docker Engine, no registry/market publication, synthetic fixtures only','P011 official signed DEFAULT Pages exact production monitoring acceptance: Linux x86_64 disposable runner, synthetic fixture only')
 s=once(s,'note "source $(git rev-parse HEAD)"','note "exact production source $(git rev-parse HEAD); prior exact packaged CI52421872604 acceptance401b14fd32ae262e8b3f26e8885def4ff5ce4d94386238df050075c5e29cba11"')
 a=s.index('# Validate the exact official AMD64 Agent binary');b=s.index('# Simulator has no exposed port',a)
 s=s[:a]+'''# Exact original official v1.4.10 DEFAULT updater; no local catalog/image/trust.
step exact-clean-images-absent python3 "$TP819_OFFICIAL_SMOKE_HELPER" clean
IMAGE='sha256:25d965dd0da7f95fd562dd21a1fb84624847dc744ad0ec5cc49b6683184a2f2b'
'''+s[b:]
 a=s.index('step start-official-agent ');b=s.index('STAGE=actual-install',a)
 s=s[:a]+'''step start-official-agent python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate
grep -Fx 'PASS stock updater default Pages exact v112 signed catalog/signature/Agent; 97 entries, 95 retained, both on-demand images absent' "$BASE/private/start-official-agent.log" >> "$E"
'''+s[b:]
 s=once(s,'P011_LOCAL_IMAGE_ID="$IMAGE"','P011_EXPECTED_IMAGE_ID="$IMAGE"')
 s=once(s,'"$CI/lab_install_p011.py"','"$CI/lab_install_official_p011.py"')
 s=once(s,'python3 "$CI/install_evidence.py" "$BASE/private/install.log" >> "$E"','''python3 "$CI/install_evidence.py" "$BASE/private/install.log" >> "$E"
grep -E '^PASS official on-demand image absent (before install|with missing CIDR|after forbidden CIDRs)$' "$BASE/private/install.log" >> "$E" || true''')
 s=once(s,'cat "$BASE/private/runtime-contract.log" >> "$E"','''cat "$BASE/private/runtime-contract.log" >> "$E"
step exact-production-running-policy python3 "$TP819_OFFICIAL_SMOKE_HELPER" running
grep -Fx 'PASS production image exact app and 17 notices; no connector image rebuild or trust override' "$BASE/private/exact-production-running-policy.log" >> "$E"
grep -Fx 'PASS exact on-demand signed P011 1.0.0 image, environment, UID/GID, read-only rootfs, caps, no privilege, explicit fixture CIDR, 10s and health' "$BASE/private/exact-production-running-policy.log" >> "$E"
step exact-release-archive-byte-check python3 "$TP819_OFFICIAL_SMOKE_HELPER" archive
grep -Fx 'PASS exact public archive SHA256 cd6bd425930a6bc04bd1d974a1e615f57ae1264be1e0e134d495927428520cac size 6604800' "$BASE/private/exact-release-archive-byte-check.log" >> "$E"''')
 s=once(s,'PASS PLATFORM ACCEPTANCE (synthetic-device test); physical hardware and formal release NOT tested','PASS P011 OFFICIAL SIGNED DEFAULT PAGES exact production 1.0.0 on-demand and three RSCP synthetic monitor usages; physical hardware NOT tested')
 for forbidden in ('lab-only-key','lab-sign-catalog','--trust-root','docker pull','docker tag','build-local-image','docker build','SSL_CERT_FILE','agent_host.py up','TP819_CATALOG_URL'):
  assert forbidden not in s,forbidden
 out.write_text(s)
if __name__=='__main__':generate(*map(pathlib.Path,sys.argv[1:]))
