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
get "$url/community.tar.gz" community.tar.gz "$sha"
printf '%s  community.tar.gz\n' "$sha" > community.sha256
cleanup_install() { rm -rf -- "$tmp"; rmdir "$root/.install-lock"; }
cleanup_install
trap - EXIT
exec python3 -IB install.py community start --archives "$root" --sha256 "$sha" --base "$root/data"
