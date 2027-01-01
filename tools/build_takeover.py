"""Package only the transfer entry, never fixture scripts, identities or state."""

import sys
from pathlib import Path
from build_trial import build, root, iso, shutil


def package(out):
    build(out)
    for n in ("tools/trial.py", "docs/trial.md", "thingspanel", "SHA256SUMS"):
        (out / n).unlink()
    for n in (
        "tools/takeover.py",
        "tools/catchup.py",
        "tools/port_bridge.py",
        "docs/takeover.md",
    ):
        shutil.copyfile(root / n, out / n)
    (out / "upgrade").write_text("""#!/bin/sh
set -eu
umask 077
exec python3 -IB "$(dirname "$0")/tools/takeover.py" "$@"
""")
    (out / "upgrade").chmod(0o700)
    (out / "SHA256SUMS").write_text(
        "".join(
            iso.digest(f) + "  " + str(f.relative_to(out)) + "\n"
            for f in sorted(out.rglob("*"))
            if f.is_file()
        )
    )


if __name__ == "__main__":
    package(Path(sys.argv[1]).absolute())
