#!/usr/bin/env bash
# Test-only exact official Agent (v121 bytes), ephemeral signing root and a synthetic device HTTP fixture.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_OS:-} == Linux && ${TP_APPROVED_AGENT_LAB:-} == 1 ]]
arch=amd64; [[ $(uname -m) != aarch64 ]] || arch=arm64
case "$arch" in amd64) agent_sha=baf9c6f92c012e97fe4797d029ffd16b3484ccbbcb097ff580699ccd08473656;; arm64) agent_sha=99882cf93a7d7e090ee0d76aa637538bc1a2d9590a690adae927149b63329c64;; esac
kind="$1"; case "$kind" in yeelight|daikin-local|lifx-local) ;; *) exit 2;; esac
network="approved-${kind}-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
fixture="$network-fixture"; denied_fixture="$network-denied"; image="$network:local"
work=$(mktemp -d); pid=; cid=
cleanup(){
  if [[ -z $cid && -f $work/candidate.id ]]; then cid=$(cat "$work/candidate.id"); fi
  [[ -z $pid ]] || { kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
  [[ -z $cid ]] || docker rm -f "$cid" >/dev/null 2>&1 || true
  docker rm -f "$fixture" "$denied_fixture" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
  docker image rm "$image" >/dev/null 2>&1 || true; rm -rf -- "$work"
}
trap cleanup EXIT
curl -fsSL --retry 3 "https://github.com/ThingsPanel/thingspanel-installer/releases/download/plugin-connectors-v1.0.21/tp-agent-linux-$arch" -o "$work/agent"
printf '%s  %s\n' "$agent_sha" "$work/agent" | sha256sum -c -
chmod 700 "$work/agent"
mkdir "$work/fixture" "$work/probe"; chmod 755 "$work/fixture" "$work/probe"
cp review/approved-agent-install/fixture.py "$work/fixture/"
cp review/approved-agent-install/probe.py "$work/probe/"
touch "$work/probe/identity.json"; chmod 666 "$work/probe/identity.json" # Synthetic identifiers only, within private lab workdir.
source="$work/source"
git init -q "$source"
sha=$(python - "$kind" <<'PY2'
import json,sys
print(json.load(open('review/approved-agent-install/source-pins.json'))[sys.argv[1]])
PY2
)
git -C "$source" fetch --depth 1 "https://github.com/ThingsPanel/thingspanel-connector-$kind.git" "$sha"
git -C "$source" checkout --detach FETCH_HEAD
[[ $(git -C "$source" rev-parse HEAD) == "$sha" ]]
[[ -z $(git -C "$source" status --porcelain) ]]
# Build & vet exact reviewed source, use the project's unmodified official OCI packer and checker.
(cd "$source"; go mod verify; go test -race -count=1 ./...; go vet ./...)
python - "$source" "$arch" "$sha" "$kind" "$work" <<'PY2'
import json,sys,pathlib
sys.path.insert(0,'tools')
import build_apache_images as b,build_connector_catalog as c
src,arch,sha,kind,work=sys.argv[1:]
work=pathlib.Path(work)
app,docs=b.build(pathlib.Path(src),arch,sha,work/'app')
# Include original repository's additional upstream notices, retaining relative paths.
for p in (pathlib.Path(src)/'licenses').rglob('*'):
    if p.is_file() and not p.is_symlink():
        docs['usr/share/doc/plugin/licenses/'+str(p.relative_to(pathlib.Path(src)/'licenses'))]=p.read_bytes()
b.package(work/'candidate.tar',kind,arch,app,docs,pathlib.Path('/etc/ssl/certs/ca-certificates.crt').read_bytes())
meta=c.image_metadata(work/'candidate.tar',arch,kind,repo_tag=f'thingspanel/{kind}-connector:1.0.1-{arch}')
print('PASS official strict archive checker',json.dumps(meta,sort_keys=True),flush=True)
(work/'metadata.json').write_text(json.dumps(meta,sort_keys=True))
PY2
docker load -i "$work/candidate.tar"
ref="thingspanel/$kind-connector:1.0.1-$arch"
image_id=$(docker image inspect --format '{{.Id}}' "$ref")
[[ "$image_id" == $(python -c 'import json,sys;print(json.load(open(sys.argv[1]))["image_id"])' "$work/metadata.json") ]]
[[ $(docker image inspect --format '{{.Config.User}}' "$ref") == 65534:65534 ]]
docker tag "$ref" "$image"
docker pull python:3.12-alpine
archive_sha=$(sha256sum "$work/candidate.tar" | awk '{print $1}')
archive_size=$(stat -c %s "$work/candidate.tar")
docker network create --internal --subnet 172.31.224.0/24 "$network" >/dev/null
start_fixture(){
  docker run -d --name "$1" --network "$network" --ip "$2" --read-only --cap-drop ALL --security-opt no-new-privileges --user 65534:65534 --mount type=bind,src="$work/fixture",dst=/lab,readonly python:3.12-alpine python -B /lab/fixture.py "$kind" "$3" >/dev/null
}
start_fixture "$fixture" 172.31.224.10 valid
start_fixture "$denied_fixture" 172.31.224.11 valid
python - "$image_id" "$work/catalog.json" "$arch" "$agent_sha" "$archive_sha" "$archive_size" "$kind" "$source/plugin-catalog-entry.example.json" <<'PY'
import json,sys,time
from pathlib import Path
kind=sys.argv[7]
e=json.load(open(sys.argv[8]))
key={'yeelight':'YEELIGHT_ALLOWED_CIDRS','daikin-local':'DAIKIN_ALLOWED_IPS','lifx-local':'LIFX_ALLOWED_IPS'}[kind]
e.update(image_id=sys.argv[1],version='1.0.1',image_platform='linux/'+sys.argv[3],image_archive_sha256=sys.argv[5],image_archive_size=int(sys.argv[6]))
e['env']=['CONNECTOR_SERVICE_IDENTIFIER='+kind,'CONNECTOR_INSTANCE_ID=synthetic-approved-agent','CONNECTOR_LISTEN_ADDR=:9001']
e['platform']['network_alias']=kind
assert e['env_user'][key]['required'] is True
Path(sys.argv[2]).write_text(json.dumps({'schema':'thingspanel.plugin-catalog.v1','version':'0.0.1-lab','target_platform':'linux/'+sys.argv[3],'agent_sha256':sys.argv[4],'published_at':int(time.time()),'release_tag':'plugin-connectors-v0.0.0','expires_at':int(time.time()+3600),'plugins':[e]}))
PY
openssl ecparam -name prime256v1 -genkey -noout -out "$work/lab-sign.key"
openssl ec -in "$work/lab-sign.key" -pubout -out "$work/lab-root.pem" >/dev/null 2>&1
openssl dgst -sha256 -sign "$work/lab-sign.key" -out "$work/catalog.json.sig" "$work/catalog.json"
rm -f "$work/lab-sign.key"
openssl dgst -sha256 -verify "$work/lab-root.pem" -signature "$work/catalog.json.sig" "$work/catalog.json"
openssl rand -hex 32 > "$work/token"; chmod 600 "$work/token"
"$work/agent" -state "$work/state.json" -init "$network"
"$work/agent" -state "$work/state.json" -socket "$work/agent.sock" -token-file "$work/token" -catalog "$work/catalog.json" -trust-root "$work/lab-root.pem" -network "$network" -secrets "$work/secrets.json" -docker-socket /var/run/docker.sock > "$work/agent.log" 2>&1 & pid=$!
for n in $(seq 1 30); do [[ ! -S "$work/agent.sock" ]] || break; sleep .2; done
[[ -S "$work/agent.sock" ]]
python - "$work" "$kind" <<'PY'
import json,sys,subprocess
from pathlib import Path
w=Path(sys.argv[1]);kind=sys.argv[2];key={'yeelight':'YEELIGHT_ALLOWED_CIDRS','daikin-local':'DAIKIN_ALLOWED_IPS','lifx-local':'LIFX_ALLOWED_IPS'}[kind];token=(w/'token').read_text().strip()
identity='pri_'+'a'*16+'.'+'b'*32
header=w/'curl.conf';header.write_text('header = "Authorization: Bearer '+token+'"\nheader = "Content-Type: application/json"\n');header.chmod(0o600)
body=w/'request.json'
def call(path,payload,ok=True):
    body.write_text(json.dumps(payload));body.chmod(0o600)
    r=subprocess.run(['curl','-sS','--unix-socket',str(w/'agent.sock'),'--config',str(header),'--data-binary','@'+str(body),'http://localhost/v1/'+path],capture_output=True,check=True)
    obj=json.loads(r.stdout)
    if bool(obj.get('ok'))!=ok: raise RuntimeError('Unexpected Agent result: '+path+' '+str(obj.get('error','')))
    print('PASS Agent',path,'ok='+str(ok),flush=True);return obj
base={'instance':kind,'generation':1,'request_key':'dtu-lab-1'}
entry=next(e for e in call('catalog',{})['catalog'] if e.get('id')==kind)
assert entry['env_user'][key]['required'] is True
call('config-put',{'instance':kind,'key':'UNDECLARED','value':'synthetic'},False)
call('accept-generation',base)
q=call('prepare',dict(base,profile=kind,identity_token=identity,values={key:'172.31.224.10/32' if kind=='yeelight' else '172.31.224.10'}))
assert q['preparation']['state']=='prepared'
(w/'candidate.id').write_text(q['preparation']['container_id'])
assert identity not in (w/'state.json').read_text()
call('grant',dict(base,grant_id='dtu-lab-grant',ttl_seconds=300));call('activate',base)
PY
cid=$(cat "$work/candidate.id")
python - "$cid" "$image_id" <<'PY'
import json,sys,subprocess
q=json.loads(subprocess.check_output(['docker','inspect',sys.argv[1]]))[0]
h=q['HostConfig'];assert q['Image']==sys.argv[2] and q['State']['Running'] and q['Config']['User']=='65534:65534' and h['ReadonlyRootfs'] and not h['Binds'] and not q['Mounts'] and not h['Privileged'] and h['CapDrop']==['ALL']
print('PASS exact candidate image, nonroot, read-only, no mounts')
PY
probe(){
 docker run --rm --network "$network" --read-only --cap-drop ALL --security-opt no-new-privileges --user 65534:65534 --mount type=bind,src="$work/probe",dst=/lab python:3.12-alpine python -B /lab/probe.py "$kind" "$1"
}
probe valid
probe denied
[[ $(docker logs "$denied_fixture" 2>&1 | grep -c SYNTHETIC_DEVICE_REQUEST || true) == 0 ]]
docker rm -f "$fixture" >/dev/null; start_fixture "$fixture" 172.31.224.10 malformed
sleep 1; probe malformed
docker rm -f "$fixture" >/dev/null; start_fixture "$fixture" 172.31.224.10 valid
sleep 1; probe recovered
python - "$kind" <<'PY2' > "$work/revoke.json"
import json,sys
print(json.dumps({'instance':sys.argv[1],'generation':1,'reason':'synthetic-review-complete'}))
PY2
curl -fsS --unix-socket "$work/agent.sock" --config "$work/curl.conf" -d @"$work/revoke.json" http://localhost/v1/revoke | python -c 'import json,sys; assert json.load(sys.stdin)["ok"]'
[[ $(docker inspect --format '{{.State.Running}}' "$cid") == false ]]
echo 'PASS strict official archive checker, actual source-candidate isolated official Agent runtime, correct synthetic readings, denied destination, malformed rejection, recovery/revoke; lab trust root only'
mkdir -p "review-candidate-output"
cp "$work/candidate.tar" "review-candidate-output/$kind-image-linux-$arch.tar"
cp "$work/metadata.json" "review-candidate-output/$kind-image-linux-$arch.json"

