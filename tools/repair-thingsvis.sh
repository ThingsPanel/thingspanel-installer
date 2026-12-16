#!/usr/bin/env bash
# ThingsPanel 社区版。适用于 PostgreSQL 已同步、ThingsVis v1.0.25.1 因 SEED_ADMIN_PASSWORD 退出。
set -euo pipefail
umask 077
cd "${1:-/opt/thingspanel}"
test -f docker-compose.yml || { echo '请在安装目录执行，或将安装目录作为第一个参数传入。' >&2; exit 1; }
docker compose config --quiet
docker compose up -d --no-recreate --wait --wait-timeout 120 postgres
if ! docker compose exec -T thingsvis-server wget -qO- --spider http://127.0.0.1:8000/api/v1/health >/dev/null 2>&1; then
    keyfile=$(mktemp .thingsvis-seed.XXXXXXXX)
    openssl rand -hex 32 > "$keyfile"
    printf '本次生成的初始化密码保存在 %s/%s，请妥善保管。已有自定义密码会保留。\n' "$PWD" "$keyfile"
    docker compose run --rm --no-deps -T --entrypoint sh thingsvis-server -ec '
        cd /app/apps/server
        test -f scripts/seed-admin.ts || { echo "Unsupported ThingsVis seed script" >&2; exit 1; }
        IFS= read -r SEED_ADMIN_PASSWORD
        export SEED_ADMIN_PASSWORD
        exec tsx scripts/seed.ts
    ' < "$keyfile"
fi
docker compose up -d --no-recreate --no-deps --wait --wait-timeout 180 thingsvis-server
docker compose exec -T thingsvis-server wget -qO- http://127.0.0.1:8000/api/v1/health
printf '\n'
docker compose up -d --no-recreate
docker compose ps thingsvis-server
