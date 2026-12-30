#!/usr/bin/env bash
# Test-only, exact review-branch push on hosted public-free disposable runner.
set -Eeuo pipefail
umask 077
CI="$(cd "$(dirname "$0")" && pwd -P)"
[[ "${GITHUB_ACTIONS:-}" = true && "${GITHUB_REPOSITORY:-}" = ThingsPanel/thingspanel-installer && "${RUNNER_ENVIRONMENT:-}" = github-hosted && "${RUNNER_OS:-}" = Linux && "${RUNNER_ARCH:-}" = X64 && "${TP819_ROUTE_REVIEW:-}" = 1 && "$(uname -m)" = x86_64 && "$EUID" = 0 ]]
[[ "${GITHUB_EVENT_NAME:-}" = push && "${GITHUB_REF:-}" = refs/heads/sam/native-metadata-operation-route ]]
[[ "$GITHUB_RUN_ID" =~ ^[1-9][0-9]*$ && "$GITHUB_RUN_ATTEMPT" =~ ^[1-9][0-9]*$ && "$RUNNER_TEMP" = /* ]]
[[ "$(docker info --format '{{.OSType}}/{{.Architecture}}')" = linux/x86_64 && -z "$(docker ps -aq)" ]]
export TP819_PROJECT="tp819-ci-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
BASE="$RUNNER_TEMP/$TP819_PROJECT"
export TP819_LAB_DIR="$BASE/lab" TP819_ROUTE_PRIVATE="$BASE/private"
EVIDENCE="$RUNNER_TEMP/$TP819_PROJECT-route-receipt"
[[ ! -e "$BASE" && ! -e "$EVIDENCE" ]]
mkdir -m700 "$BASE" "$EVIDENCE"
mkdir -m700 "$TP819_LAB_DIR" "$TP819_ROUTE_PRIVATE"
E="$EVIDENCE/acceptance.txt"; :>"$E"; STAGE=init
note(){ printf '%s\n' "$*" | tee -a "$E"; }
step(){ STAGE="$1";shift;note "START $STAGE";if "$@" > "$BASE/private/$STAGE.log" 2>&1;then note "PASS $STAGE";grep -E '^PASS GATE (actual ordinary owners, inactive metadata-only device and genuine async operation receipt|old stock frontend cannot read exact accepted native operation|patched frontend owner exact receipt, foreign and no bearer denied, device still inactive|registry transient detected, retry exact pins once)$' "$BASE/private/$STAGE.log" >> "$E" || true;else rc=$?;grep -E '^FAIL RECEIPT GATE (endpoint|transport|legacy-owner-api|owner-login|actual-tenant|stock-version|fresh-stock|admin-init|separate-tenants|device-created|device-inactive-no-runtime|actual-operation-accepted|actual-location|old-route-not-native|patched-owner-receipt|patched-foreign-denied|patched-no-bearer-denied|still-inactive|runner|private-state|unexpected|registry-retry-failed|registry-pull-unclassified)$' "$BASE/private/$STAGE.log" >> "$E" || true;return "$rc";fi; }
finish(){ rc=$?;set +e;((rc==0)) || note "FAIL $STAGE exit=$rc"; if [[ -f "$TP819_LAB_DIR/docker-compose.yml" && -f "$TP819_LAB_DIR/.env" ]];then (cd "$TP819_LAB_DIR";docker compose down --volumes --remove-orphans) > /dev/null 2>&1 || true; fi; if [[ -z "$(docker ps -aq --filter "label=com.docker.compose.project=$TP819_PROJECT")" && -z "$(docker volume ls -q --filter "label=com.docker.compose.project=$TP819_PROJECT")" && -z "$(docker network ls -q --filter "label=com.docker.compose.project=$TP819_PROJECT")" ]]; then note "PASS exact disposable fixture cleanup"; else note "FAIL exact disposable fixture cleanup";rc=1;fi;rm -rf -- "$BASE";exit "$rc"; }
trap finish EXIT
note 'Actual stock frontend native operation receipt routing only; no Agent, Modbus, real device, runtime registration or export completion claim'
# The source resides beside this exact checked-in runner; CI lints it independently.
# shellcheck disable=SC1091
source "$CI/official_stock_prefix.sh"
step genuine-private-receipt python3 "$CI/receipt_probe.py" setup
step old-stock-route python3 "$CI/receipt_probe.py" old
STAGE=one-line-private-proxy-change
python3 - <<'PY'
from pathlib import Path
p=Path('niginx.conf');text=p.read_text()
old='|connection-providers|device-configurations|configurable-devices)(/|$)'
new='|connection-providers|device-configurations|configurable-devices|metadata-operations)(/|$)'
assert text.count(old)==1 and new not in text
# In-place change preserves Docker's mounted inode, only in disposable private stack.
p.write_text(text.replace(old,new))
PY
step patched-nginx-syntax docker compose exec -T frontend nginx -t
actual=$(docker compose exec -T frontend sha256sum /etc/nginx/nginx.conf | awk '{print $1}')
[[ "$actual" = "$(sha256sum niginx.conf | awk '{print $1}')" ]]
step patched-nginx-reload docker compose exec -T frontend nginx -s reload
sleep 2
step patched-actual-receipt python3 "$CI/receipt_probe.py" patched
note 'PASS genuine same native operation receipt old route denied, patched owner exact, foreign/no bearer denied'
