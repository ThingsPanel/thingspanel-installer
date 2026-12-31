#!/usr/bin/env bash
# Review-only native source archive preparation. No production signatures, tags or publishing.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_OS:-} == Linux && ${TP_SIX_ARCHIVE_REVIEW:-} == 1 ]]
arch=amd64; [[ $(uname -m) != aarch64 ]] || arch=arm64
kind="$1"; case "$kind" in wot-td|nut|rtl-433|unifi-network|ecowitt-local|hoymiles-dtu) ;; *) exit 2;; esac
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
sha=$(python - "$kind" <<'PY2'
import json,sys
print(json.load(open('review/six-candidate-preflight/pins.json'))[sys.argv[1]])
PY2
)
src="$work/source"
git init -q "$src"
git -C "$src" fetch --depth 1 "https://github.com/ThingsPanel/thingspanel-connector-$kind.git" "$sha"
git -C "$src" checkout --detach FETCH_HEAD
[[ $(git -C "$src" rev-parse HEAD) == "$sha" && -z $(git -C "$src" status --porcelain) ]]
(cd "$src"; go mod verify)
mkdir -p review-six-output
python - "$src" "$arch" "$sha" "$kind" "$work" <<'PY2'
import json,sys,pathlib
sys.path.insert(0,'tools')
import build_apache_images as b,build_connector_catalog as c
src,arch,sha,kind,work=sys.argv[1:]
src=pathlib.Path(src);work=pathlib.Path(work)
e=json.loads((src/'plugin-catalog-entry.example.json').read_text())
assert e['version']=='1.0.1' and e['id']==kind
app,docs=b.build(src,arch,sha,work/'app')
for p in (src/'licenses').rglob('*'):
    if p.is_file() and not p.is_symlink():
        docs['usr/share/doc/plugin/licenses/'+str(p.relative_to(src/'licenses'))]=p.read_bytes()
target=pathlib.Path('review-six-output')/f'{kind}-image-linux-{arch}.tar'
b.package(target,kind,arch,app,docs,pathlib.Path('/etc/ssl/certs/ca-certificates.crt').read_bytes())
meta=c.image_metadata(target,arch,kind,repo_tag=f'thingspanel/{kind}-connector:1.0.1-{arch}')
print('PASS strict official archive checker',json.dumps(meta,sort_keys=True),flush=True)
target.with_suffix('.json').write_text(json.dumps(dict(meta,source_sha=sha),sort_keys=True))
PY2
ref="thingspanel/$kind-connector:1.0.1-$arch"
docker load -i "review-six-output/$kind-image-linux-$arch.tar"
[[ $(docker image inspect --format '{{.Id}}' "$ref") == $(python -c 'import json,sys;print(json.load(open(sys.argv[1]))["image_id"])' "review-six-output/$kind-image-linux-$arch.json") ]]
[[ $(docker image inspect --format '{{.Config.User}}' "$ref") == 65534:65534 ]]
echo "PASS exact native candidate archive load $kind $arch (not signed or deployed)"
