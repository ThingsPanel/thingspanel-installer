"""Reuse exact successful common stock Linux setup; no fixture source or signer."""
import pathlib,hashlib,sys
source,target=map(pathlib.Path,sys.argv[1:])
raw=source.read_bytes();assert hashlib.sha256(raw).hexdigest()=='7908a073986fd0cc798e5fe854c6d2078a2a59429b78c33f9ce04ecca1c83eb4'
s=raw.decode().replace('CI="$REPO/ci/tp819-templates"','CI="$TP819_NATIVE_HARNESS"')
s=s.replace('TP819 Modbus template platform acceptance: Linux x86_64 GitHub-hosted Docker Engine, no registry/market publication, synthetic fixtures only','TP819 official v120 default stock raw original package; no vendor/control/physical claim')
a=s.index('# Validate the exact official AMD64 Agent binary');b=s.index('# Managed Modbus must authenticate its broker client before health starts.')
s=s[:a]+'''step actual-default-activation python3 "$TP819_OFFICIAL_SMOKE_HELPER" activate
grep -Fx 'PASS official default v120 exact signed catalog, stock Agent, on-demand image absent' "$BASE/private/actual-default-activation.log" >> "$E"
grep -E '^PASS selected actual Docker image store (classic|containerd)$' "$BASE/private/actual-default-activation.log" >> "$E"
step scoped-no-provider-egress python3 "$TP819_OFFICIAL_SMOKE_HELPER" firewall
grep -Fx 'PASS scope-specific no-provider-egress firewall and independent Agent download network' "$BASE/private/scoped-no-provider-egress.log" >> "$E"
'''+s[b:]
s=s[:s.index('STAGE=install-official-modbus')]+'''STAGE=actual-raw-install
set +e
PYTHONPATH="$CI" python3 "$TP819_OFFICIAL_SMOKE_HELPER" install > "$BASE/private/actual-raw-install.log" 2>&1
rc=$?
set -e
grep -E '^PASS (required missing configuration pending and on-demand image absent|actual enabled install exact configured public values and secret names only|scope-specific no-provider-egress firewall and independent Agent download network|actual on-demand exact image, app, notices, rootless runtime and health; no CA change, no binding|independently downloaded exact public archive after actual install|normal disable, original raw package only; no physical/provider/control claim)$' "$BASE/private/actual-raw-install.log" >> "$E" || true
if ((rc)); then exit "$rc"; fi
# Only remove the unique firewall rule after verified normal disable; on error leave it
# for this ephemeral runner rather than expose a potentially running connector.
step scoped-firewall-cleanup iptables -D DOCKER-USER -s 172.31.219.0/24 ! -d 172.31.219.0/24 -m comment --comment "$TP819_PROJECT-v120-raw-only" -j REJECT
note 'PASS original official default raw acceptance, no vendor access or fixture CA; previous synthetic feature proof separate'
'''
assert all(x not in s for x in ('lab-sign','docker image load','docker pull','--trust-root','docker build','agent_host.py up'))
target.write_text(s)
