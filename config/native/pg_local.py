"""Offline PostgreSQL backup and network fencing primitives."""
BACKUP = """set -eu
work=$(mktemp -d)
trap 'if test -f "$work/base/postmaster.pid"; then pg_ctl -D "$work/base" -m fast -w stop >/dev/null || exit 1; fi; rm -rf "$work"' EXIT
pg_basebackup -h /var/run/postgresql -U postgres -D "$work/base" -c fast -X stream -w
pg_verifybackup "$work/base" >/dev/null
pg_ctl -D "$work/base" -l "$work/log" -o "-c listen_addresses='' -k $work -p 55435 -c archive_mode=off" -w start >/dev/null
export PGHOST="$work" PGPORT=55435
(
@SNAP@
) > "$work/checksums"
cmp - "$work/checksums"
pg_ctl -D "$work/base" -m fast -w stop >/dev/null
LC_ALL=C pg_controldata "$work/base" | grep -Eq '^Database cluster state: +shut down$'
tar -C "$work/base" -cf - .
"""
SNAP = """set -eu
set -o pipefail
(
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
names="ThingsPanel automation device_metadata notification connector_runtime"
jobs=""
for name in $names; do
  (pg_dump -U postgres -d "$name" -a -n public -n thingsvis -n _timescaledb_internal | sha256sum > "$dir/$name") &
  jobs="$jobs $!"
done
for pid in $jobs; do wait "$pid"; done
for name in $names; do cat "$dir/$name"; done
)
"""
FENCE = """set -eu
cd "$PGDATA"
test ! -e pg_hba.pre-cut
cp -p pg_hba.conf pg_hba.pre-cut
{ echo 'host all all 0.0.0.0/0 reject'; echo 'host all all ::0/0 reject'; cat pg_hba.pre-cut; } > pg_hba.next
chmod 600 pg_hba.next
mv pg_hba.next pg_hba.conf
pg_ctl reload >/dev/null
for n in $(seq 1 40); do
    if LC_ALL=C psql -w -U postgres -h 127.0.0.1 -c 'SELECT 1' 2>&1 |grep -q 'pg_hba.conf rejects'; then exit 0; fi
    sleep .05
done
exit 1
"""
UNFENCE = """set -eu
cd "$PGDATA"
if test -f pg_hba.pre-cut; then mv pg_hba.pre-cut pg_hba.conf; pg_ctl reload; fi
"""
