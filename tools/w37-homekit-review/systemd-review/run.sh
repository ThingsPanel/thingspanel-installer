#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_OS:-} == Linux && $(id -u) == 0 ]]
base=$(cd "$(dirname "$0")/.." && pwd -P)
for p in /opt/tp-home-bridge /etc/tp-home-bridge /var/lib/tp-home-bridge /run/tp-home-bridge-ci /etc/systemd/system/tp-home-bridge.service /etc/systemd/system/tp-home-broker.service; do [[ ! -e "$p" ]]; done
! getent passwd tp-home-broker >/dev/null; ! getent passwd tp-home-bridge >/dev/null
! ip netns list | grep -q '^w37-lan-client\b'
# All paths/names are reserved for this ephemeral CI job only; never touch a live install.
mode=${1:-synthetic}; [[ $mode == synthetic || $mode == stock ]]; fixture_pid=''; stage=init
cleanup(){ rc=$?; set +e; systemctl stop tp-home-bridge tp-home-broker >/dev/null 2>&1; [[ -z $fixture_pid ]] || kill "$fixture_pid" 2>/dev/null; ip netns del w37-lan-client 2>/dev/null; ip link del w37-veth 2>/dev/null; if ((rc)); then echo "FAIL stage=$stage"; grep -E "^DIAG [A-Za-z]+ [A-Za-z0-9_.,:]+$" /tmp/w37-fixture.log 2>/dev/null || true; journalctl -u tp-home-broker -u tp-home-bridge --no-pager -o cat | grep -E "^companion refused (role|runtime) [A-Za-z]+ [A-Za-z0-9_.,:]+$" || true; systemctl show tp-home-bridge tp-home-broker -p ActiveState -p SubState -p Result -p ExecMainStatus 2>/dev/null; fi; exit "$rc"; }
trap cleanup EXIT
useradd --system --user-group --shell /usr/sbin/nologin --no-create-home tp-home-broker
useradd --system --user-group --shell /usr/sbin/nologin --no-create-home tp-home-bridge
install -d -m 0755 /opt/tp-home-bridge
install -m 0644 "$base"/*.py /opt/tp-home-bridge/
install -d -m 0755 /opt/tp-home-bridge/systemd-review
install -m 0644 "$base"/systemd-review/*.py /opt/tp-home-bridge/systemd-review/
python3 -m venv /opt/tp-home-bridge/venv
/opt/tp-home-bridge/venv/bin/pip -q install -r "$base/requirements-test.txt" paho-mqtt==2.1.0 > /tmp/w37-pip.log 2>&1
chmod -R a+rX /opt/tp-home-bridge/venv
install -m 0644 "$base"/systemd-review/*.service /etc/systemd/system/
systemd-analyze verify /etc/systemd/system/tp-home-broker.service /etc/systemd/system/tp-home-bridge.service
systemctl daemon-reload
# Independent actual Linux network stack over disposable veth. No real LAN or phones.
ip netns add w37-lan-client
ip link add w37-veth type veth peer name w37-peer
ip link set w37-peer netns w37-lan-client
ip addr add 192.168.231.1/30 dev w37-veth
# host .1 and remote .2 within /30, use no default route
ip link set w37-veth up
ip netns exec w37-lan-client ip addr add 192.168.231.2/30 dev w37-peer
ip netns exec w37-lan-client ip link set lo up
ip netns exec w37-lan-client ip link set w37-peer up
stage=fixture-start
if [[ $mode == stock ]]; then
  [[ "${TP819_LAB_DIR:-}" == "$RUNNER_TEMP/$TP819_PROJECT/stack" ]]
  /opt/tp-home-bridge/venv/bin/python "$base/systemd-review/stock_fixture.py" >/tmp/w37-fixture.log 2>&1 & fixture_pid=$!
else
  /opt/tp-home-bridge/venv/bin/python /opt/tp-home-bridge/systemd-review/provision_fixture.py >/tmp/w37-fixture.log 2>&1 & fixture_pid=$!
fi
for i in $(seq 1 240); do [[ ! -f /run/tp-home-bridge-ci/ready ]] || break; kill -0 "$fixture_pid"; sleep .2; done
[[ -f /run/tp-home-bridge-ci/ready ]]
stage=broker-start
systemctl start tp-home-broker
for i in $(seq 1 40); do ss -ltn | grep -Fq '127.0.0.1:51876' && break; sleep .2; done
ss -ltn | grep -Fq '127.0.0.1:51876'
stage=bridge-start
systemctl start tp-home-bridge
for i in $(seq 1 40); do ss -ltn | grep -Fq '192.168.231.1:51877' && break; sleep .2; done
ss -ltn | grep -Fq '192.168.231.1:51877'
for role in bridge broker; do
 pid=$(systemctl show "tp-home-$role" -p MainPID --value); [[ $pid -gt 1 ]]; grep -q '^NoNewPrivs:[[:space:]]*1' "/proc/$pid/status"; grep -q '^CapEff:[[:space:]]*0000000000000000' "/proc/$pid/status"
done
! runuser -u tp-home-bridge -- test -r /etc/tp-home-bridge/broker/upstream.key
! runuser -u tp-home-broker -- test -r /etc/tp-home-bridge/bridge/master
! runuser -u tp-home-bridge -- test -w /opt/tp-home-bridge/companion_runtime.py
note(){ echo "PASS $*"; }
stage=lan-pair
note independent service users and zero effective capabilities
ip netns exec w37-lan-client /opt/tp-home-bridge/venv/bin/python /opt/tp-home-bridge/systemd-review/lan_client.py pair /run/tp-home-bridge-ci/record
[[ $(cat /run/tp-home-bridge-ci/posts) == 1 ]] || { sleep .3; [[ $(cat /run/tp-home-bridge-ci/posts) == 1 ]]; }
note independent network stack Bonjour HAP pairing and verified command
systemctl stop tp-home-bridge
python3 - <<'PY'
import json
from pathlib import Path
p=Path('/etc/tp-home-bridge/bridge/config.json');v=json.loads(p.read_text());v['bindings'][0]['name']='Renamed switch';v['enrollment_file']=None;p.write_text(json.dumps(v))
PY
stage=bridge-start
systemctl start tp-home-bridge
stage=lan-restart
ip netns exec w37-lan-client /opt/tp-home-bridge/venv/bin/python /opt/tp-home-bridge/systemd-review/lan_client.py restart /run/tp-home-bridge-ci/record
[[ $(cat /run/tp-home-bridge-ci/posts) == 2 ]] || { sleep .3; [[ $(cat /run/tp-home-bridge-ci/posts) == 2 ]]; }
note persistent pairing identity and configuration version across service recreation

if [[ $mode == stock ]]; then
  stage=stock-revoke
  touch /run/tp-home-bridge-ci/revoke
  for i in $(seq 1 30); do [[ ! -f /run/tp-home-bridge-ci/revoked ]] || break; kill -0 "$fixture_pid"; sleep .2; done
  [[ -f /run/tp-home-bridge-ci/revoked ]]
  ip netns exec w37-lan-client /opt/tp-home-bridge/venv/bin/python /opt/tp-home-bridge/systemd-review/lan_client.py revoked /run/tp-home-bridge-ci/record
  sleep .5; [[ $(cat /run/tp-home-bridge-ci/posts) == 2 ]]
  note actual stock native MQTT plus separate systemd users plus independent Bonjour HAP and revoked key denial
fi
