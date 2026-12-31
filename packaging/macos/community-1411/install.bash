#!/bin/bash
set -euo pipefail
umask 077
die() { echo "$*" >&2; exit 1; }
[[ $(uname -sm) == 'Darwin arm64' && $EUID != 0 ]] || die '仅支持 Apple Silicon Mac 普通用户，请勿用 sudo 或 Rosetta。'
root="$HOME/tp-ce-1411"
[[ ! -L "$root" && "$HOME" == /* && "$HOME" != *[[:space:]]* ]] || die '请使用无空格的普通用户目录。'
if [[ -e "$root" ]]; then
  [[ -d "$root" && $(stat -f '%u:%Lp' "$root") == "$EUID:700" && -f "$root/.community-1411" ]] || die '目录已占用，已保留原有文件。'
else
  mkdir -m 700 "$root"
  touch "$root/.community-1411"
fi
cd "$root"
mkdir .install-lock || die "安装器正在运行，检查 $root/.install-lock"
tmp=$(mktemp -d "$root/build.XXXXXX")
trap 'rm -rf -- "$tmp"; rmdir "$root/.install-lock"' EXIT
get() {
  if [[ -f "$2" ]] && printf '%s  %s\n' "$3" "$2" | shasum -a 256 -c - >/dev/null 2>&1; then return; fi
  /usr/bin/curl -q --proto '=https' --proto-redir '=https' -fLsS --retry 3 --connect-timeout 20 "$1" -o "$tmp/file"
  printf '%s  %s\n' "$3" "$tmp/file" | shasum -a 256 -c - || die '下载校验失败'
  mv "$tmp/file" "$2"
}
export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:/usr/bin:/bin:/usr/sbin:/sbin"
if ! command -v brew >/dev/null; then
  echo '需要安装 Homebrew，可能要求输入本机管理员密码。'
  curl -q -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh -o "$tmp/brew.sh"
  /bin/bash "$tmp/brew.sh" </dev/tty
fi
export HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_CLEANUP=1
missing=()
for dep in python@3.12 postgresql@18 redis openssl@3 cmake cjson libmicrohttpd pkgconf; do
  [[ -d /opt/homebrew/opt/$dep ]] || missing+=("$dep")
done
if (( ${#missing[@]} )); then brew install "${missing[@]}" </dev/tty; fi
export PATH="$root/venv/bin:$root/deps:/opt/homebrew/opt/postgresql@18/bin:/opt/homebrew/opt/openssl@3/bin:$PATH"
if [[ ! -x venv/bin/python3 ]]; then /opt/homebrew/opt/python@3.12/bin/python3.12 -m venv venv; fi
if ! python3 -IB -c 'import yaml; assert yaml.__version__=="6.0.3"' 2>/dev/null; then
  echo 'PyYAML==6.0.3 --hash=sha256:fc09d0aa354569bc501d4e787133afc08552722d3ab34836a80547331bb5d4a0' > "$tmp/python.txt"
  python3 -Im pip --isolated install --only-binary=:all: --require-hashes -r "$tmp/python.txt"
fi
export TP_TIMESCALE_DIR="$root/deps"
if [[ ! -f deps/.ready ]]; then
  echo '正在准备数据库扩展和 MQTT 服务，首次编译需要几分钟。'
  mkdir "$tmp/ts" "$tmp/mq" "$tmp/deps" "$tmp/deps/extension"
  get https://codeload.github.com/timescale/timescaledb/tar.gz/2.25.2 "$tmp/ts.tgz" 179d281a4977cdb29ad4416affdc00015d217bb79450e073ea7e8e144f9da9b4
  get https://codeload.github.com/eclipse-mosquitto/mosquitto/tar.gz/99fa50f30e325609394c324c8ff71cfbbe95d8ab "$tmp/mq.tgz" 7b138e9da51c1d680f757db34ab463e4e341b78679d585aa99cc7c6e5addf5c8
  tar xzf "$tmp/ts.tgz" -C "$tmp/ts" --strip-components 1
  tar xzf "$tmp/mq.tgz" -C "$tmp/mq" --strip-components 1
  build_deps() (
    set -e
    cd "$tmp"
    cmake -S ts -B db -DREGRESS_CHECKS=OFF -DPG_CONFIG="$(command -v pg_config)" -DCMAKE_BUILD_TYPE=Release -DOPENSSL_ROOT_DIR=/opt/homebrew/opt/openssl@3
    cmake --build db -j4
    cp db/src/loader/timescaledb.dylib db/src/timescaledb-2.25.2.dylib db/tsl/src/timescaledb-tsl-2.25.2.dylib deps/
    cp db/sql/timescaledb--2.25.2.sql deps/extension/
    sed 's|\$libdir/||g' db/timescaledb.control > deps/extension/timescaledb.control
    # Keep the TLS headers and libraries on the same major version.
    echo 'target_include_directories(mosquitto BEFORE PRIVATE /opt/homebrew/opt/openssl@3/include)' >> mq/src/CMakeLists.txt
    cmake -S mq -B broker -DCMAKE_BUILD_TYPE=Release -DWITH_DOCS=OFF -DWITH_TESTS=OFF -DOPENSSL_ROOT_DIR=/opt/homebrew/opt/openssl@3
    cmake --build broker --target mosquitto -j4
    cp broker/src/mosquitto deps/
    touch deps/.ready
  )
  trap 'tail -15 build.log >&2' ERR
  build_deps > build.log 2>&1
  trap - ERR
  mv "$tmp/deps" deps
fi
url=https://github.com/ThingsPanel/thingspanel-installer/releases/download/v1.4.11
sha=11bdea57f810277071db11049e8aefa66060d9c55b28b5f9acc01d35bea5ab8f
echo '正在校验 ThingsPanel 社区版 v1.4.11'
get "$url/install.py" install.py 5fca441f681b1a2ee8214565b613cc42025a97e244f5d02347e5030b54be0db7
if ! printf '%s  community.tar.gz\n' "$sha" | shasum -a 256 -c - >/dev/null 2>&1; then
  mkdir -p downloads
  python3 -IB - "$url" "$sha" <<'PYTHON'
import concurrent.futures, hashlib, os, pathlib, subprocess, sys

url, expected = sys.argv[1:]
checks = """09651df4cea71b7953e6989e4a01e1e24e33689d09df32e61bdd1f9e98d4fa77  community.tar.gz.part-00
5252becd1492868420e5fc70bff4fc9975fb178214be9dd60a0c758aa12d83f1  community.tar.gz.part-01
efaa355bc16bcb5702161b6153d900b82d69e1097165e5da62ff0a44509cbdaf  community.tar.gz.part-02
82b9c0ba9f6e640081ee5f29ffc5f2926029c2538475b597c8be808d789ed2e4  community.tar.gz.part-03
67630fd9a3b81545874320c1216212d3306fd7cb50959fa56b6b5ef6816d12ab  community.tar.gz.part-04
9d5778abbe08ba7343c608889edd7d102ce1abfefead81596cef4ae657065763  community.tar.gz.part-05
875de28e38dc454fedd54ad9a8e1297f4b57090e356aa999d2d55edf5517c980  community.tar.gz.part-06
4bc329399d2b70e6fc11a6f3c8a1dbe8f0e8621f67141d900e25f228b36a64cb  community.tar.gz.part-07
8b98ba995bd3a7768f385722f7c5abce2fad97f27c79c97a54bdebf44ab9d942  community.tar.gz.part-08
bbd172524d2c193bb256836407b0465d980d8f286390693f494f67529c1f2218  community.tar.gz.part-09
5f6a2c255f1369efc4190dccee89e0b26dfe1d060b8bf1aa0655c55bc8c55ed8  community.tar.gz.part-10
e94c098c89530674605d1e7a882c02baee5bc285dfd46968364770e7b21a938b  community.tar.gz.part-11
312070ccd75cf6d932664b137cdb9070173917d231613a01e5e0a3d45390516a  community.tar.gz.part-12
ec593e373ef344c3d62465eacc2ab1e2991c30c03b12ff7464436da3b0f4ece8  community.tar.gz.part-13
9ec5512c1b359ed94402f73432bbb2b9326dbc3fdd7b4d61aa4667a24caa5063  community.tar.gz.part-14
49c77172cbe2a77c2846d830f0f93d8566f4cbc9032cfccef313b9243b14c0e7  community.tar.gz.part-15
686ac4a75d941dc5b3b4b681d29b853efef2605008bcd520d1236042bfc76ee2  community.tar.gz.part-16
9b8ec5027ce9e85048246b7e6d61a2a49834d34d0ca177d0afd84cadff4a54e8  community.tar.gz.part-17
1ceb47755b80a0938012c1376ab4b2fd926626f0b4394b73b4a0926f69a6255a  community.tar.gz.part-18
d171d308ce96d132bef5b90a8dbbb62c22e670a51dbe17944252f625001ff8c1  community.tar.gz.part-19
781f31051c3f90633f6602e65d320f8c9b103f36814a3d3f044ecadcb48005f5  community.tar.gz.part-20
ec250db056a92c6f714a050d563c4a583755f8e162a283d98aea543e8aeeb584  community.tar.gz.part-21
99572d7abcf10650ab13b370bd239d4aa2e766e0458263e24f2c0e3e42b64a6e  community.tar.gz.part-22
68f5300387bbba38b329b590a23bf3ffc0d4ca9ef778f982dfa4d5773993d4bd  community.tar.gz.part-23
d3da1b7a7aba4517ea12e45087c18030e59a927cbbe35844c36abc4cf825067e  community.tar.gz.part-24
1f0a8653e583a09981eff27b7406b56dbe49a95e58b20d5a53fe828112eb2fc6  community.tar.gz.part-25
ca15f08e2e30b2207e2e7b3305c32319579ca137acc1269aea14909d81d66c6e  community.tar.gz.part-26
ce75933067e5ee601c286ed54229b9d967af0abe677cf13984f6a5d1651a3695  community.tar.gz.part-27
16412448de634cbd48d741030fcda22dbcda39045f2138bda0110f97370df24e  community.tar.gz.part-28
8c8f79d39240503b25b7c57b6abc3c1d3958080e32ddc519b6f08138717485eb  community.tar.gz.part-29
0b7c6831111e1b0c399c91463536bd75791e2f49d5a1252cbe989e3280a9de97  community.tar.gz.part-30
bb2ea96ae150c531ed769458ff108e0f8f69519bdbd4c064b18abb6be626840b  community.tar.gz.part-31
3056a0b773b4ce2d448eff098d6de169e5ab54f11bff7b16fd78eca437ff1d7b  community.tar.gz.part-32
c736041ba50abc2e1d9dd26f9c4fffb58ad923565fb8cde7f78dc286f681627d  community.tar.gz.part-33
0fa6799f1a13dc42d549319e9a56bdd7886ad1b4bdef1e0cdf57788fc15bf865  community.tar.gz.part-34
923ed458249e1ef726d422829df8d21b22138ae477d965b87c351c840bdb1154  community.tar.gz.part-35
1b754e7b7c3546d7f4a9a1df09e823b5edf719ca15154bec5e0dd002bf0de447  community.tar.gz.part-36
906bef32b6715192cf47eb7b4623304975e57b0ef13c47e6db53d81e97b56926  community.tar.gz.part-37
b81e34d7b8057fe7a09345406c998699b8bf5eda1a197cbf280cf32edcf44155  community.tar.gz.part-38""".splitlines()

def fetch(line):
    digest, name = line.split()
    path = pathlib.Path('downloads') / name
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        subprocess.run(['/usr/bin/curl','-q','--proto','=https','--proto-redir','=https',
                        '-fsSL','--retry','4','--connect-timeout','20','-o',path,url+'/'+name],check=True)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError('分片校验失败 '+name)
    return path

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    with open('downloads/combined.tmp','wb') as output:
        for i, path in enumerate(pool.map(fetch,checks),1):
            output.write(path.read_bytes())
            print(f'下载校验 {i}/{len(checks)}', flush=True)
with open('downloads/combined.tmp','rb') as output:
    if hashlib.file_digest(output,'sha256').hexdigest()!=expected:
        sys.exit('完整安装包校验失败')
os.replace('downloads/combined.tmp','community.tar.gz')
for line in checks:
    (pathlib.Path('downloads')/line.split()[1]).unlink()
PYTHON
fi

printf '%s  community.tar.gz\n' "$sha" > community.sha256
cleanup_install() { rm -rf -- "$tmp"; rmdir "$root/.install-lock"; }
cleanup_install
trap - EXIT
exec python3 -IB install.py community start --archives "$root" --sha256 "$sha" --base "$root/data"
