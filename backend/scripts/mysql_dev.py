"""管理群星闪耀使用的项目内 MySQL 实例（127.0.0.1:3307）。

用法：
    python scripts/mysql_dev.py start
    python scripts/mysql_dev.py stop
    python scripts/mysql_dev.py status

可通过 MYSQL_BIN_DIR 指定 MySQL 的 bin 目录（默认 Windows 安装路径或 PATH）。
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR / "data" / "mysql"
ERROR_LOG = BACKEND_DIR / "data" / "mysql-dev.err"
PID_FILE = BACKEND_DIR / "data" / "mysql-dev.pid"
HOST = "127.0.0.1"
PORT = 3307


def _binary(name: str) -> str:
    suffix = ".exe" if os.name == "nt" else ""
    explicit = os.environ.get("MYSQL_BIN_DIR")
    if explicit:
        return str(Path(explicit) / (name + suffix))
    found = shutil.which(name)
    if found:
        return found
    fallback = (
        Path(r"C:\Program Files\MySQL\MySQL Server 9.7\bin") / (name + suffix)
    )
    if fallback.exists():
        return str(fallback)
    raise SystemExit(
        "找不到 {}，请安装 MySQL 或设置 MYSQL_BIN_DIR 环境变量。".format(name)
    )


def _is_running() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.8)
        return sock.connect_ex((HOST, PORT)) == 0


def _initialize(mysqld: str) -> None:
    if (DATA_DIR / "mysql").exists():
        return
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    basedir = Path(mysqld).resolve().parents[1]
    print("初始化数据目录 {} ...".format(DATA_DIR))
    subprocess.run(
        [
            mysqld,
            "--no-defaults",
            "--initialize-insecure",
            "--basedir={}".format(basedir),
            "--datadir={}".format(DATA_DIR),
            "--log-error={}".format(ERROR_LOG),
        ],
        check=True,
    )


def command_start() -> None:
    if _is_running():
        print("MySQL 已在 {}:{} 运行。".format(HOST, PORT))
        return
    mysqld = _binary("mysqld")
    _initialize(mysqld)
    basedir = Path(mysqld).resolve().parents[1]
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    process = subprocess.Popen(
        [
            mysqld,
            "--no-defaults",
            "--basedir={}".format(basedir),
            "--datadir={}".format(DATA_DIR),
            "--port={}".format(PORT),
            "--bind-address={}".format(HOST),
            "--mysqlx=OFF",
            "--skip-log-bin",
            "--character-set-server=utf8mb4",
            "--collation-server=utf8mb4_unicode_ci",
            "--pid-file={}".format(PID_FILE),
            "--log-error={}".format(ERROR_LOG),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    for _ in range(60):
        if _is_running():
            print("MySQL 已启动：{}:{}（数据目录 {}）".format(HOST, PORT, DATA_DIR))
            return
        if process.poll() is not None:
            break
        time.sleep(0.5)
    raise SystemExit("MySQL 启动失败，请查看 {}".format(ERROR_LOG))


def command_stop() -> None:
    if not _is_running():
        print("MySQL 未在运行。")
        return
    mysqladmin = _binary("mysqladmin")
    subprocess.run(
        [
            mysqladmin,
            "-h",
            HOST,
            "-P",
            str(PORT),
            "-uroot",
            "--skip-password",
            "shutdown",
        ],
        check=False,
    )
    print("已发送停止指令。")


def command_status() -> None:
    print(
        "MySQL {} · {}:{}".format(
            "运行中" if _is_running() else "未运行", HOST, PORT
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="项目内 MySQL 管理")
    parser.add_argument("action", choices=["start", "stop", "status"])
    action = parser.parse_args().action
    {"start": command_start, "stop": command_stop, "status": command_status}[action]()


if __name__ == "__main__":
    sys.exit(main())