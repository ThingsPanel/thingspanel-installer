#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_OS:-} == Linux && $(id -u) == 0 ]]
base=$(cd "$(dirname "$0")/.." && pwd -P)
for p in /etc/tp-home-bridge /var/lib/tp-home-bridge /run/tp-home-bridge-ci; do [[ ! -e "$p" ]]; done
! getent passwd tp-home-broker >/dev/null; ! getent passwd tp-home-bridge >/dev/null
! ip netns list | grep -q '^w37-lan-client\b'
fixture_pid=''; stage=init
cleanup(){ rc=$?; set +e; if ((rc)); then echo "FAIL stage=$stage"; for n in w37-broker w37-bridge; do docker logs "$n" 2>&1 | grep -E '^companion refused (role|runtime) [A-Za-z]+ [A-Za-z0-9_.,:]+$' || true; done; fi; docker rm -f w37-broker w37-bridge >/dev/null 2>&1; [[ -z $fixture_pid ]] || kill "$fixture_pid" 2>/dev/null; ip netns del w37-lan-client 2>/dev/null; ip link del w37-veth 2>/dev/null; exit "$rc"; }; trap cleanup EXIT
stage=build
arch=$(uname -m)
case "$arch" in x86_64) dockerfile=Dockerfile;; aarch64) dockerfile=Dockerfile.arm64;; *) exit 2;; esac
docker build -f "$base/container/$dockerfile" -t w37-review:local "$base"
useradd --system --uid 10001 --user-group --shell /usr/sbin/nologin --no-create-home tp-home-broker
useradd --system --uid 10002 --user-group --shell /usr/sbin/nologin --no-create-home tp-home-bridge
install -d -o 10002 -g 10002 -m 0700 /var/lib/tp-home-bridge
ip netns add w37-lan-client; ip link add w37-veth type veth peer name w37-peer; ip link set w37-peer netns w37-lan-client; ip addr add 192.168.231.1/30 dev w37-veth; ip link set w37-veth up; ip netns exec w37-lan-client ip addr add 192.168.231.2/30 dev w37-peer; ip netns exec w37-lan-client ip link set lo up; ip netns exec w37-lan-client ip link set w37-peer up
stage=fixture
"$TP819_PYTHON" "$base/systemd-review/provision_fixture.py" >/tmp/w37-container-fixture.log 2>&1 & fixture_pid=$!
for i in $(seq 1 100); do [[ ! -f /run/tp-home-bridge-ci/ready ]] || break; kill -0 "$fixture_pid"; sleep .2; done
[[ -f /run/tp-home-bridge-ci/ready ]]
start_broker(){ docker run -d --name w37-broker --user 10001:10001 --network host --cap-drop ALL --security-opt no-new-privileges --read-only --mount type=bind,source=/etc/tp-home-bridge/broker,target=/etc/tp-home-bridge/broker,readonly w37-review:local broker /etc/tp-home-bridge/broker/config.json >/dev/null; }
start_bridge(){ docker run -d --name w37-bridge --user 10002:10002 --network host --cap-drop ALL --security-opt no-new-privileges --read-only --mount type=bind,source=/etc/tp-home-bridge/bridge,target=/etc/tp-home-bridge/bridge,readonly --mount type=bind,source=/var/lib/tp-home-bridge,target=/var/lib/tp-home-bridge w37-review:local bridge /etc/tp-home-bridge/bridge/config.json >/dev/null; }
wait_port(){ for i in $(seq 1 60); do ss -ltn | grep -Fq "$1" && return; sleep .2; done; return 1; }
stage=broker; start_broker; wait_port 127.0.0.1:51876
stage=bridge; start_bridge; wait_port 192.168.231.1:51877
for n in w37-broker w37-bridge; do
 [[ $(docker inspect -f '{{.HostConfig.Privileged}} {{.HostConfig.ReadonlyRootfs}}' "$n") == 'false true' ]]
 docker exec "$n" python -c 'import pathlib; s=pathlib.Path("/proc/self/status").read_text(); assert "CapEff:\t0000000000000000" in s and "NoNewPrivs:\t1" in s'
done
! docker exec w37-bridge test -e /etc/tp-home-bridge/broker/upstream.key
! docker exec w37-broker test -e /etc/tp-home-bridge/bridge/master
stage=pair
ip netns exec w37-lan-client "$TP819_PYTHON" "$base/systemd-review/lan_client.py" pair /run/tp-home-bridge-ci/record
sleep .4; [[ $(cat /run/tp-home-bridge-ci/posts) == 1 ]]
docker rm -f w37-bridge >/dev/null
python3 - <<'PY'
import json
from pathlib import Path
p=Path('/etc/tp-home-bridge/bridge/config.json');v=json.loads(p.read_text());v['bindings'][0]['name']='Renamed container switch';v['enrollment_file']=None;p.write_text(json.dumps(v))
PY
stage=recreate; start_bridge; wait_port 192.168.231.1:51877
ip netns exec w37-lan-client "$TP819_PYTHON" "$base/systemd-review/lan_client.py" restart /run/tp-home-bridge-ci/record
sleep .4; [[ $(cat /run/tp-home-bridge-ci/posts) == 2 ]]
echo 'PASS actual Docker image separate nonroot read-only containers, virtual LAN Bonjour, encrypted pairing, verified control, recreation and pairing identity'
