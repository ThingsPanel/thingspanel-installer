#!/usr/bin/env bash
set -Eeuo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux && "${RUNNER_ARCH:-}" == X64 ]]
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d "${RUNNER_TEMP:?}/tp-archive-import.XXXXXX")
result="$here/import-evidence.txt"
: > "$result"
note(){ printf '%s\n' "$*" | tee -a "$result"; }
NS="tp-archive-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
# Never import into application/default namespaces, never use production Docker socket.
sock="unix://$work/docker.sock"
cleanup(){
 set +e
 if [[ -f "$work/dockerd.pid" ]] && [[ "$(cat "$work/dockerd.pid")" =~ ^[0-9]+$ ]]; then sudo kill -- "$(cat "$work/dockerd.pid")"; fi
 if [[ -f "$work/containerd.pid" ]] && [[ "$(cat "$work/containerd.pid")" =~ ^[0-9]+$ ]]; then sudo kill -- "$(cat "$work/containerd.pid")"; fi
}
trap cleanup EXIT
note 'START reconstruct exact ECHONET two archives'
python3 "$here/fetch_pack.py" --only echonet-lite
note "PASS deterministic ECHONET archive lock verified"
# Launch dedicated classic Docker image-store daemon, in a disposable hosted runner; isolated root,
# socket and exec root, private bridge disabled. Explicitly disable containerd snapshotter.
cat > "$work/docker.json" <<'JSON'
{"features":{"containerd-snapshotter":false},"storage-driver":"vfs","iptables":false,"bridge":"none","ip-forward":false,"ip-masq":false}
JSON
# The runner owns the private temp directory; log redirection intentionally remains unprivileged.
# shellcheck disable=SC2024
sudo dockerd --config-file "$work/docker.json" --data-root "$work/docker-data" --exec-root "$work/docker-exec" --pidfile "$work/dockerd.pid" --host "$sock" > "$work/dockerd.log" 2>&1 &
for _ in $(seq 1 45);do
 if sudo docker --host "$sock" info >/dev/null 2>&1;then break;fi
 sleep 2
done
[[ "$(sudo docker --host "$sock" info --format '{{.Driver}}')" == vfs ]]
note 'PASS isolated classic Docker vfs daemon'
# Private independent containerd instance; import without unpacking (works across two architectures).
# shellcheck disable=SC2024
sudo bash -c 'echo $$ > "$1"; exec containerd --address "$2" --root "$3" --state "$4"' _ "$work/containerd.pid" "$work/containerd.sock" "$work/ctr-root" "$work/ctr-state" > "$work/containerd.log" 2>&1 &
for _ in $(seq 1 45);do
 if sudo ctr --address "$work/containerd.sock" version >/dev/null 2>&1;then break; fi
 sleep 2
done
sudo ctr --address "$work/containerd.sock" version >/dev/null
note "PASS isolated containerd namespace $NS"
python3 - "$here/expected-lock.json" <<'PY' > "$work/rows"
import json,sys
for name,e in sorted(json.load(open(sys.argv[1])).items()):
 if name!='echonet-lite':continue
 for arch,m in sorted(e['architectures'].items()):
  print(name,e['version'],arch,m['image_id'],m['manifest_id'])
PY
while read -r id version arch config manifest;do
 archive="$here/archives/$id-image-linux-$arch.tar"
 ref="thingspanel/$id-connector:$version-$arch"
 # shellcheck disable=SC2024
 sudo docker --host "$sock" load -i "$archive" > "$work/docker-load.log" 2>&1
 actual="$(sudo docker --host "$sock" image inspect "$ref" --format '{{.Id}} {{.Os}}/{{.Architecture}}')"
 [[ "$actual" == "$config linux/$arch" ]]
 note "PASS Docker load $id $arch config=$config"
 # shellcheck disable=SC2024
 sudo ctr --address "$work/containerd.sock" --namespace "$NS" images import --no-unpack --platform "linux/$arch" "$archive" > "$work/ctr-import.log" 2>&1
 # Exact reference may be normalized docker.io; require one named entry (not index/digest alias).
 target="$(sudo ctr --address "$work/containerd.sock" --namespace "$NS" images list | awk -v ref="docker.io/$ref" -v short="$ref" '$1==ref || $1==short {print $3}')"
 [[ "$target" == "$manifest" ]]
 # Verify stored manifest's config digest as further independent cross-check.
 actual="$(sudo ctr --address "$work/containerd.sock" --namespace "$NS" content get "$manifest" | python3 -c 'import json,sys; print(json.load(sys.stdin)["config"]["digest"])')"
 [[ "$actual" == "$config" ]]
 note "PASS containerd import $id $arch manifest=$manifest"
done < "$work/rows"
note 'PASS 2 Docker loads, 2 containerd imports; metadata only, no ARM runtime or production signing'
