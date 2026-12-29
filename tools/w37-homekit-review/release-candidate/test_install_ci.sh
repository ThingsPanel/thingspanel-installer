#!/usr/bin/env bash
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_OS:-} == Linux && $(id -u) != 0 ]]
cd "$(dirname "$0")/.."
python3 -m venv "$RUNNER_TEMP/w37-package-env"
py="$RUNNER_TEMP/w37-package-env/bin/python"
"$py" release-candidate/fetch_locked.py
"$py" release-candidate/build_release.py
pkg=$(realpath ../homekit-bridge-0.1.0-rc.1-amd64.tar.gz)
[[ $(sha256sum "$pkg" | cut -d' ' -f1) == dbbb4ba4a12768899ac021455d6a1ff430519467c750abe2ebbfbd2f4388df38 ]]
mkdir "$RUNNER_TEMP/w37-release-extract"; tar -xzf "$pkg" -C "$RUNNER_TEMP/w37-release-extract"
dest="$RUNNER_TEMP/w37-release-extract/homekit-bridge-0.1.0-rc.1-amd64"
(cd "$dest" && sha256sum -c SHA256SUMS >/dev/null)
sudo bash "$dest/install-review.sh" --fresh-review-install
for role in broker bridge; do
  getent passwd "tp-home-$role" >/dev/null
  [[ $(sudo stat -c '%a' "/etc/tp-home-bridge/$role") == 700 ]]
  ! systemctl is-enabled "tp-home-$role" >/dev/null 2>&1
  ! systemctl is-active "tp-home-$role" >/dev/null 2>&1
done
[[ $(sudo stat -c '%a' /etc/tp-home-bridge) == 711 ]]
! ss -ltn | grep -Eq ':(51876|51877)\b'
! sudo bash "$dest/install-review.sh" --fresh-review-install
! sudo -u tp-home-bridge test -w /opt/tp-home-bridge/companion_runtime.py
sudo /opt/tp-home-bridge/venv/bin/python -m pip check
printf '%s\n' 'PASS exact archive bytes, offline installation, role isolation, no auto-start, duplicate install refusal'
