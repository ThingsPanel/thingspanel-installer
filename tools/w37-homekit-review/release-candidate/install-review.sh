#!/usr/bin/env bash
# Exact offline install for fresh Ubuntu 24.04 amd64 review host; no auto-start,
# no customer data access, no firewall changes. Existing installations refused.
set -euo pipefail
umask 077
[[ $(id -u) == 0 && $(uname -m) == x86_64 ]]
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]]
python3 -c 'import sys; assert sys.version_info[:2]==(3,12)'
[[ ${1:-} == --fresh-review-install && $# == 1 ]]
base=$(cd "$(dirname "$0")" && pwd -P)
(cd "$base" && sha256sum -c SHA256SUMS >/dev/null)
for p in /opt/tp-home-bridge /etc/tp-home-bridge /var/lib/tp-home-bridge /etc/systemd/system/tp-home-bridge.service /etc/systemd/system/tp-home-broker.service; do [[ ! -e "$p" && ! -L "$p" ]]; done
! getent passwd tp-home-broker >/dev/null; ! getent passwd tp-home-bridge >/dev/null
! getent group tp-home-broker >/dev/null; ! getent group tp-home-bridge >/dev/null
python3 -m venv --help >/dev/null
useradd --system --user-group --shell /usr/sbin/nologin --no-create-home tp-home-broker
useradd --system --user-group --shell /usr/sbin/nologin --no-create-home tp-home-bridge
install -d -m 0755 /opt/tp-home-bridge
install -m 0644 "$base"/runtime/*.py /opt/tp-home-bridge/
python3 -m venv /opt/tp-home-bridge/venv
/opt/tp-home-bridge/venv/bin/pip install --disable-pip-version-check --no-index --find-links "$base/wheels" --require-hashes -r "$base/runtime-amd64-cp312.lock"
/opt/tp-home-bridge/venv/bin/pip check
chmod -R a+rX /opt/tp-home-bridge/venv
install -d -m 0711 /etc/tp-home-bridge
for role in broker bridge; do
  install -d -o "tp-home-$role" -g "tp-home-$role" -m 0700 "/etc/tp-home-bridge/$role"
  install -m 0644 "$base/systemd/tp-home-$role.service" /etc/systemd/system/
done
systemd-analyze verify /etc/systemd/system/tp-home-broker.service /etc/systemd/system/tp-home-bridge.service
systemctl daemon-reload
printf '%s\n' 'Review runtime installed; NOT configured, NOT enabled, NOT started. Follow the owner guide. No firewall or CE changes.'
