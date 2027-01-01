"""Build the private, runnable ARM64 upgrade rehearsal medium from frozen inputs."""

import importlib.metadata
import json
import os
import shutil
import subprocess as sp
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "config/native"))
import isolated as iso
import yaml

TAG = "c03deef1057ae9c24d959ac4b62ea37f9bec0651"
OLD = {
    "vue": "56a366a98500330aaf324cd2fda173a5b5a30bf071f5e7cc7da9e64013900394",
    "go": "eb1409e8804845420f634a74c314ffc6debd580e52c19d4e6ce8cb8d8e7b0281",
    "mosquitto": "6524a7dd80b3885f95b8f16e5879303b38dc7485a97876f97453b760cf47cecd",
    "encore": "b3aee8860fbbd9d1141ae1ddd9af16b572abc2176f102af0f09250e057f9586c",
}


def build(out):
    os.umask(0o077)
    os.chdir(root)
    iso.require(
        not os.getenv("DOCKER_HOST")
        and iso.docker(
            "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
        ).startswith("unix:///"),
        "local Docker only",
    )
    out.mkdir(mode=0o700)
    for n in [
        *iso.FILES,
        "config/native/isolated.py",
        "config/native/pg_local.py",
        "upgrade.sh",
        "VERSION",
        "tools/trial.py",
        "docs/trial.md",
    ]:
        dest = out / n
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / n, dest)
        if n in iso.FILES:
            iso.require(iso.digest(dest) == iso.FILES[n], "file drift")
    for n in ["VERSION", *iso.FILES]:
        dest = out / "legacy" / n
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(sp.check_output(["git", "show", TAG + ":" + n]))
    for f in Path(yaml.__file__).parent.glob("*.py"):
        (out / "yaml").mkdir(exist_ok=True)
        shutil.copyfile(f, out / "yaml" / f.name)
    (lic,) = [f for f in importlib.metadata.files("PyYAML") if f.name == "LICENSE"]
    shutil.copyfile(lic.locate(), out / "yaml/LICENSE")
    iso.PINS.update(
        {
            "registry.cn-hangzhou.aliyuncs.com/thingspanel/thingspanel-"
            + k
            + ":v1.4.9": "sha256:" + v
            for k, v in OLD.items()
        }
    )
    ids = iso.images()
    iso.require(all(x[1] == "arm64" for x in ids.values()), "arm64 only")
    (out / "images.json").write_text(json.dumps(dict(ids=ids, pins=iso.PINS)))
    (out / "thingspanel").write_text("""#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
exec python3 -IB tools/trial.py "$@"
""")
    (out / "thingspanel").chmod(0o700)
    (out / "SHA256SUMS").write_text(
        "".join(
            iso.digest(f) + "  " + str(f.relative_to(out)) + "\n"
            for f in sorted(out.rglob("*"))
            if f.is_file()
        )
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]).absolute())
