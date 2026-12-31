#!/usr/bin/env python3.12
"""Run a verified ThingsPanel macOS archive in a dedicated local instance."""

import argparse
import fcntl
import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PORTS = {"community": 54810}


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_archive(folder, edition, expected):
    require(re.fullmatch("[0-9a-f]{64}", expected), "请指定可信交付记录中的完整 SHA-256")
    archive = folder / (edition + ".tar.gz")
    recorded = (folder / (edition + ".sha256")).read_text().strip()
    require(recorded == expected + "  " + archive.name and digest(archive) == expected,
            "版别、交付摘要或原包不匹配")
    return archive


def check_ports(base):
    offsets = [2, 3, 4, 5, 6, 7, 8, 9, 40, 101]
    for offset in offsets:
        try:
            with socket.socket() as listener:
                # Match runtime.py. An outgoing connection is not a listening server.
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(("127.0.0.1", base + offset))
                listener.listen()
        except OSError as exc:
            raise SystemExit(f"本机端口 {base + offset} 不可用，未停止其他服务") from exc


def checked_output(cmd, stage, *, timeout=30, **options):
    try:
        return subprocess.check_output(cmd, timeout=timeout, **options)
    except subprocess.TimeoutExpired:
        raise SystemExit(f"{stage}超时（{timeout} 秒），已停止。请检查本机负载和管理员状态") from None


def environment():
    require(platform.system() == "Darwin" and platform.machine() == "arm64" and os.getuid() != 0,
            "需要 Apple Silicon Mac 上的普通用户")
    require(sys.version_info >= (3, 12), "需要 Python 3.12 或更新版本")
    env = {k: os.environ[k] for k in ("HOME", "LANG", "TMPDIR", "USER") if k in os.environ}
    env.update(PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
               GOMAXPROCS="2", GOTELEMETRY="off", ENCORE_NO_TELEMETRY="1")
    for exe in ("python3", "postgres", "psql", "pg_ctl", "pg_config", "initdb", "redis-server",
                "mosquitto", "openssl", "/usr/bin/sandbox-exec"):
        require(shutil.which(exe, path=env["PATH"]), f"缺少运行依赖 {exe}")

    def output(*cmd):
        return checked_output(cmd, f"依赖检查 {cmd[0]}", env=env, stderr=subprocess.DEVNULL, text=True).strip()

    output("python3", "-B", "-c", "import yaml")
    require(output("postgres", "--version").startswith("postgres (PostgreSQL) 18."), "需要 PostgreSQL 18")
    require((Path(output("pg_config", "--sharedir")) / "extension/pgcrypto.control").is_file(), "缺少 pgcrypto")
    require(output("openssl", "version").startswith("OpenSSL 3."), "需要 OpenSSL 3")
    require(output("mosquitto", "-h").splitlines()[:1] == ["mosquitto version 2.1.2"], "需要 Mosquitto 2.1.2")
    ts = Path(os.environ.get("TP_TIMESCALE_DIR", ""))
    require(ts.is_absolute(), "TP_TIMESCALE_DIR 必须为绝对路径")
    for name in ("timescaledb.dylib", "timescaledb-2.25.2.dylib", "timescaledb-tsl-2.25.2.dylib",
                 "extension/timescaledb.control"):
        require((ts / name).is_file(), "检查 TP_TIMESCALE_DIR 及 TimescaleDB 2.25.2")
    env["TP_TIMESCALE_DIR"] = str(ts.resolve())
    return env


def install(archive, expected, edition, dest, env):
    require(shutil.disk_usage(dest.parent).free >= 2 * 1024**3, "试装空间不足 2 GiB")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp)
        with archive.open("rb") as stream:
            require(hashlib.file_digest(stream, "sha256").hexdigest() == expected, "解包前原包已变化")
            stream.seek(0)
            subprocess.run(["/usr/bin/tar", "-xzpf", "-", "-C", stage], stdin=stream, check=True, env=env)
        app = stage / edition
        meta = json.loads((app / "assembly.json").read_bytes())
        require((meta["system"], meta["architecture"], meta["edition"]) == ("Darwin", "arm64", edition),
                "原包平台或版别不符合预期")
        command = [sys.executable, "-IB", app / "prepare-local.py", app, stage / "p"]
        subprocess.run(command, check=True, env=env)
        (stage / "source.sha256").write_text(expected)
        require(not dest.exists(), "目标目录已经存在，停止安装")
        stage.rename(dest)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="按版校验与试装，重复启动复用本机实例。")
    parser.add_argument("edition", choices=PORTS)
    parser.add_argument("mode", choices=["check", "install", "start"], nargs="?", default="start")
    parser.add_argument("--archives", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--base", type=Path, required=True)
    args = parser.parse_args()
    edition = args.edition
    port = PORTS[edition]
    env = environment()
    base = args.base.resolve()
    dest = base / edition
    profile = dest / "p"
    app = dest / edition
    require(len(os.fsencode(profile)) <= 86 and not any(c in str(dest) for c in " \t\n\r#':"),
            "请使用较短且无空格等特殊字符的试装目录")
    archive = check_archive(args.archives, edition, args.sha256)
    check_ports(port)
    print(edition, "归档、依赖和端口检查通过", args.sha256, flush=True)
    if args.mode == "check":
        return
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(base.stat().st_uid == os.getuid() and base.stat().st_mode & 0o077 == 0,
            "私有试装根目录应归本人所有且权限为 0700")
    with (base / (edition + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not dest.exists():
            install(archive, args.sha256, edition, dest, env)
        require(not dest.is_symlink() and not profile.is_symlink() and not app.is_symlink()
                and (dest / "source.sha256").read_text() == args.sha256
                and (profile / "edition").read_text().strip() == edition,
                "目录来源不符，请另建试装根目录，不要覆盖旧库")
        command = ["/bin/bash", str(app / "start.sh"), str(profile)]
        if not (profile / "initialized").is_file():
            subprocess.run(command + ["--migrate-only"], cwd=app, env=env, check=True)
        if args.mode == "install":
            print(edition, "新装初始化就绪")
            return
        print(f"等待 ready 后在网页创建首位管理员，访问 http://127.0.0.1:{port + 7}/ ，按 Ctrl+C 停止", flush=True)
        os.set_inheritable(lock.fileno(), True)
        os.execve("/bin/bash", command, env)


if __name__ == "__main__":
    try:
        main()
    except (EOFError, OSError, subprocess.SubprocessError, KeyError, ValueError) as exc:
        sys.exit("试装已停止，请检查依赖、归档、系统依赖和安装目录。错误类型 " + type(exc).__name__)
