"""Verify a detached signature over an isolated plan before using the existing pinned entry."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from config.native.release_manifest import load_trust_root, verify_signature


def run(op, job, signature, key, key_hash):
    if op not in ("rehearse", "execute", "recover"):
        raise ValueError("unsupported operation")
    if (
        key.is_symlink()
        or signature.is_symlink()
        or key.stat().st_size > 4096
        or signature.stat().st_size > 256
    ):
        raise ValueError("invalid signature input")
    path = job / "plan.json"
    if (
        job.resolve() != job
        or job.stat().st_uid != os.getuid()
        or job.stat().st_mode & 0o077
        or path.is_symlink()
        or path.stat().st_size > 1048576
    ):
        raise ValueError("private job required")
    import tempfile

    body = path.read_bytes()
    public = key.read_bytes()
    if hashlib.sha256(public).hexdigest() != key_hash:
        raise ValueError("unexpected trust root")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "trusted.pem"
        root.write_bytes(public)
        verify_signature(body, signature.read_bytes(), load_trust_root(root))
    subprocess.run(
        [
            "bash",
            ROOT / "upgrade.sh",
            "--isolated-install",
            op,
            job,
            hashlib.sha256(body).hexdigest(),
        ],
        cwd=ROOT,
        check=True,
    )


if __name__ == "__main__":
    if len(sys.argv) != 6:
        raise SystemExit("OP JOB SIGNATURE PUBLIC_KEY TRUSTED_KEY_SHA256")
    run(
        sys.argv[1],
        Path(sys.argv[2]).absolute(),
        Path(sys.argv[3]),
        Path(sys.argv[4]),
        sys.argv[5],
    )
