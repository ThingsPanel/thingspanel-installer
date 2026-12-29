#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux && "${RUNNER_ARCH:-}" == X64 ]]
[[ "$(id -u)" == 0 && "$TP819_PROJECT" =~ ^tp819-ci-[0-9]+-[0-9]+$ ]]
[[ "$TP819_LAB_DIR" == "$RUNNER_TEMP/$TP819_PROJECT/stack" && "$TP819_EVIDENCE" == "$RUNNER_TEMP/$TP819_PROJECT/evidence" ]]
CI=$(cd "$(dirname "$0")" && pwd -P)
BASE=$(dirname "$TP819_LAB_DIR")
mkdir -m 700 -p "$TP819_LAB_DIR" "$TP819_EVIDENCE" "$BASE/private"
E="$TP819_EVIDENCE/acceptance.txt"; : > "$E"
STAGE=init
note(){ printf '%s\n' "$*" | tee -a "$E"; }
step(){ STAGE="$1"; shift; note "START $STAGE"; "$@" > "$BASE/private/$STAGE.log" 2>&1; note "PASS $STAGE"; }
finish(){
  rc=$?; set +e
  if ((rc)); then
    note "FAIL $STAGE exit=$rc; private logs withheld"
    if [[ "$STAGE" == W37-stock-bridge ]]; then
        grep -E "^(GATE [A-Za-z0-9 +_-]+|DIAG [A-Za-z]+ [A-Za-z0-9_.,:]+|PASS actual [A-Za-z0-9 +_-]+)$" "$BASE/private/$STAGE.log" | tee -a "$E" || true
    fi
  fi
  if [[ -f "$TP819_LAB_DIR/docker-compose.yml" && -f "$TP819_LAB_DIR/.env" ]]; then
    (cd "$TP819_LAB_DIR" && docker compose ps --format '{{.Service}} {{.State}} {{.Health}}') 2>/dev/null >> "$E"
    (cd "$TP819_LAB_DIR" && docker compose down --volumes --remove-orphans) >/dev/null 2>&1 || true
  fi
  rm -rf -- "$BASE/private" "$TP819_LAB_DIR"
  exit "$rc"
}
trap finish EXIT
note 'W37 real stock CE 1.4.10 / backend 1.4.9, ephemeral authorized synthetic MQTT only; no publication'
git init -q "$BASE/private/installer-source"
git -C "$BASE/private/installer-source" remote add origin https://github.com/ThingsPanel/thingspanel-installer.git
step fetch-official-release git -C "$BASE/private/installer-source" fetch --depth=1 origin refs/tags/v1.4.10
actual=$(git -C "$BASE/private/installer-source" rev-parse 'FETCH_HEAD^{commit}')
[[ "$actual" == a2c8b50b8caea78b704056494ee2a0445151c03b ]]
git -C "$BASE/private/installer-source" archive "$actual" | tar -xf - -C "$TP819_LAB_DIR"
note "PASS exact stock installer $actual"
cd "$TP819_LAB_DIR"
step prepare-stack python3 "$CI/prepare_stack.py" "$PWD"
step native-prepare python3 config/native/prepare.py
step pull-official docker compose pull
step native-bootstrap python3 config/native/prepare.py --bootstrap
step start-stack docker compose up -d --pull never --wait --wait-timeout 360
step verify-platform python3 config/native/prepare.py --verify
step stock-api-version python3 -c 'import urllib.request,json; r=json.load(urllib.request.urlopen("http://127.0.0.1:58140/api/v1/sys_version",timeout=15)); assert r["data"]["version"]=="v1.4.9"'
if [[ "${W37_INTEGRATED:-}" == 1 ]]; then
  STAGE=W37-integrated-companion
  bash "$CI/../systemd-review/run.sh" stock | tee -a "$E"
else
step W37-stock-bridge "$TP819_PYTHON" "$CI/stock_smoke.py"
# Only exact user-visible predetermined PASS lines, never raw logs.
grep -Fx 'PASS actual stock MQTT owner telemetry' "$BASE/private/W37-stock-bridge.log" >> "$E"
grep -Fx 'PASS actual stock API key + durable command + native MQTT ACK + independent observed state + encrypted HAP' "$BASE/private/W37-stock-bridge.log" >> "$E"
grep -Fx 'PASS actual revoked API key cannot execute new command' "$BASE/private/W37-stock-bridge.log" >> "$E"

fi
