"""Refuse to publish a new installer until Pages serves its matching files."""
import hashlib
from pathlib import Path
import sys
from time import sleep
import subprocess

FILES = ("VERSION", "niginx.conf", "docker-compose.yml", "install.sh", "install.bash", "upgrade.sh",
         "install.ps1", "install.core.ps1", "upgrade.ps1", "config/native/update.py", "config/native/isolated.py")


def check(root, fetch):
    missing = []
    for name in FILES:
        local = (root / name).read_bytes()
        try:
            served = fetch(name)
        except OSError:
            missing.append(name)
            continue
        if hashlib.sha256(served).digest() != hashlib.sha256(local).digest():
            missing.append(name)
    return missing


def fetch_file(name):
    try:
        return subprocess.check_output(["curl", "-fsSL", "--proto", "=https",
                                        "--max-time", "15", "--max-filesize", "4194304",
                                        "https://install.thingspanel.io/" + name])
    except subprocess.CalledProcessError as error:
        raise OSError("Could not download " + name) from error


if __name__ == "__main__":
    for attempt in range(25):
        stale = check(Path.cwd(), fetch_file)
        if not stale:
            print("Installation site matches release checkout")
            sys.exit(0)
        print("Waiting for installation site:", ", ".join(stale), flush=True)
        if attempt < 24:
            sleep(30)
    sys.exit("Site has not converged. No release created.")
