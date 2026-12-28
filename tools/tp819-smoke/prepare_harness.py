"""Use exact tested P001 fixture harness but replace lab-signing/image-build block.
Production platform source, stock Agent, and public trust are not patched.
"""
import hashlib,pathlib,sys
source,helper,out=map(pathlib.Path,sys.argv[1:]);import subprocess
assert subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()=='3f4a5f419ca369aee60238ba561fdfd55ea7d662'
raw=(source/'ci/v1410/run.sh').read_bytes()
assert hashlib.sha256(raw).hexdigest()=='3abb6c549347be0365f2c94cfad5bf528db1e4f557f1257a0e512bf209707ee6'
s=raw.decode()
start=s.index('# Validate the exact official AMD64 Agent binary')
end=s.index('# Simulator has no exposed port',start)
s=s[:start]+'''# Official signed release or actual official Pages stage only.
[[ "${TP819_OFFICIAL_SMOKE_MODE:-}" == release || "${TP819_OFFICIAL_SMOKE_MODE:-}" == pages ]]
note "official signed smoke mode $TP819_OFFICIAL_SMOKE_MODE, release plugin-connectors-v1.0.4, catalog 1.6.0"
IMAGE='sha256:dffd4eaac1ee47b0268441d29ffd5a9dc06c5c2f48b1198c03fb18f57ae74463'
step exact-clean-image-absent python3 "$TP819_OFFICIAL_SMOKE_HELPER" clean
'''+s[end:]
a=s.index('step start-official-agent ');z=s.index('\nSTAGE=actual-install',a)
s=s[:a]+'''step start-official-agent python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate "$TP819_OFFICIAL_SMOKE_MODE" "$BASE/private"
note 'PASS official unmodified linux/amd64 Agent SHA256 baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656'
note "PASS official signed v1.0.4 catalog and clean on-demand P001 image absent before install, $IMAGE"
step actual-stock-catalog-baseline python3 "$(dirname "$TP819_OFFICIAL_SMOKE_HELPER")/catalog_baseline.py" "$CI"
note 'PASS actual stock Agent catalog API preserves http-adapter 1.2.1 alongside http-poll 1.0.1'
'''+s[z:]
needle="note 'PASS actual activated container exact source image, UID/GID 65534:65534, read-only rootfs, all caps dropped, no new privileges, explicit fixture CIDR'"
assert s.count(needle)==1
s=s.replace(needle,needle+'''
step exact-release-archive-byte-check python3 "$TP819_OFFICIAL_SMOKE_HELPER" archive
note 'PASS actual public release http-poll-image-linux-amd64.tar SHA256 fece13964f2f0e0ec405f0029bc621c0dc2c078dfadeda77addc0a4548f12875 size 6707200'
''')
s=s.replace("note 'PASS PLATFORM ACCEPTANCE (synthetic-device test); physical hardware and formal release NOT tested'","""if [[ "$TP819_OFFICIAL_SMOKE_MODE" == release ]]; then
 note 'PASS OFFICIAL SIGNED P001 RELEASE INSTALL; release asset preactivation isolated synthetic fixture only, Pages not tested'
else
 note 'PASS OFFICIAL SIGNED P001 PAGES INSTALL; official Pages default signed bundle synthetic fixture only'
fi
note 'Physical hardware and real external service not tested'""")
assert 'lab-only-key' not in s and 'lab-signing-key' not in s and 'build-local-image' not in s and 'docker pull' not in s
out.write_text(s)
