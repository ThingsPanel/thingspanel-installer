#!/bin/bash
# Run once on a Linux host with systemd, Docker Compose, and the community backend.
# Verify the release checksums before running this script as root.
set -euo pipefail
umask 077
if [[ $EUID != 0 || $# != 3 || ! $1 =~ ^[a-zA-Z0-9_-]+$ || ! $2 =~ ^https://[a-zA-Z0-9.-]+(:[0-9]+)?$ || ! $3 =~ ^https://[a-zA-Z0-9.-]+(:[0-9]+)?$ || $2 == "$3" ]]; then
    echo "Usage: sudo bash $0 TENANT_ID https://platform.example.org https://editor.example.org" >&2
    exit 2
fi
dir=/opt/thingspanel-node-red-agent
unit=/etc/systemd/system/tp-node-red-agent.service
[[ ! -e $dir && ! -e $unit ]] || { echo 'Already configured. Do not overwrite keys or state.' >&2; exit 1; }
cd "$(dirname "$0")"
archive=thingspanel-node-red-0.1.4-linux-amd64.tar.gz
[[ -f $archive && -f tp-app-agent && $(uname -m) == x86_64 ]]
docker compose version
docker info >/dev/null
python3 -c 'import sys; assert sys.version_info >= (3,9)'
command -v openssl >/dev/null
instance=$(printf %s "$1" | sha256sum | cut -c1-16)
mkdir -m 700 "$dir"
mkdir "$dir"/{bin,secrets,run,state,package}
install -m 700 tp-app-agent "$dir/bin/"
tar -xzf "$archive" --no-same-owner -C "$dir/package" --strip-components=1
cd "$dir"
(cd package && sha256sum --quiet -c SHA256SUMS)
openssl rand -hex 32 >secrets/token
openssl rand -hex 32 >secrets/sso
chgrp 1000 secrets/sso
chmod 640 secrets/sso
cat >bin/manage <<'MANAGE'
#!/bin/sh
set -eu
case "$1" in
    status|version)
        if [ -S /var/run/docker.sock ] && [ -z "${DOCKER_HOST:-}${DOCKER_CONTEXT:-}" ]; then
            /opt/thingspanel-node-red-agent/bin/tp-app-agent -read "$1" && exit 0
        fi
        ;;
    install|enable|upgrade)
        test -f "$TP_API_KEY_FILE" && test ! -L "$TP_API_KEY_FILE" || exit 1
        chgrp 1000 "$TP_API_KEY_FILE"
        chmod 0640 "$TP_API_KEY_FILE"
        ;;
esac
exec /opt/thingspanel-node-red-agent/package/manage.sh "$@"
MANAGE
chmod 700 bin/manage
cat >agent.env <<ENV
TP_NODE_RED_MANAGER=$dir/bin/manage
NR_INSTANCE_ID=tp-nr-$instance
NR_PORT=1881
NR_STATE_ROOT=$dir/state
NR_SSO_SECRET_FILE=$dir/secrets/sso
TP_API_KEY_FILE=$dir/secrets/api.key
TP_PLATFORM_URL=$2
ENV
cat >backend.env <<ENV
TP_NODE_RED_MANAGED=true
TP_NODE_RED_TENANT_ID=$1
TP_NODE_RED_EDITOR_URL=$3
TP_NODE_RED_AGENT_SOCKET=$dir/run/agent.sock
TP_NODE_RED_AGENT_TOKEN_FILE=$dir/secrets/token
NR_SSO_SECRET_FILE=$dir/secrets/sso
TP_API_KEY_FILE=$dir/secrets/api.key
ENV
cat >"$unit" <<UNIT
[Unit]
Description=ThingsPanel private Node-RED installation agent
After=docker.service
Requires=docker.service
[Service]
EnvironmentFile=$dir/agent.env
ExecStart=$dir/bin/tp-app-agent -socket $dir/run/agent.sock -token-file $dir/secrets/token
Restart=on-failure
NoNewPrivileges=true
PrivateTmp=true
[Install]
WantedBy=multi-user.target
UNIT
chmod 644 "$unit"
systemctl daemon-reload
systemctl enable --now tp-node-red-agent.service
echo "Load $dir/backend.env in the backend on this host. Proxy $3 to http://127.0.0.1:1881 including WebSocket upgrades."
