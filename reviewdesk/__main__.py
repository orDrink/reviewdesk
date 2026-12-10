"""Launch the browser-based local workspace."""

import argparse
import os
import sqlite3
import time
import webbrowser
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from urllib.request import ProxyHandler, build_opener

import uvicorn

from .app import create_app
from .backup import BackupError, create_backup, restore_backup, verify_backup


@contextmanager
def workspace_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def open_when_ready(url: str):
    opener = build_opener(ProxyHandler({}))
    for _ in range(50):
        try:
            with opener.open(f"{url}api/health", timeout=0.4) as result:
                if result.status == 200:
                    webbrowser.open(url)
                    return
        except OSError:
            time.sleep(0.2)


def backup_command(args):
    if args.verify_backup:
        count = verify_backup(args.verify_backup)
        print(f"备份校验通过，包含 {count} 份原始附件。")
    elif args.restore:
        count = restore_backup(args.restore, args.data_dir)
        print(f"已恢复到 {args.data_dir}，包含 {count} 份原始附件。")
    else:
        if not args.data_dir.is_dir():
            raise BackupError("找不到数据目录，请检查 --data-dir。")
        with workspace_lock(args.data_dir / ".running.lock"):
            count = create_backup(args.data_dir, args.backup)
        print(f"备份已保存到 {args.backup}，包含 {count} 份原始附件。")


def main():
    parser = argparse.ArgumentParser(description="ReviewDesk 审稿台")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path,
                        default=Path(os.environ.get("REVIEWDESK_DATA_DIR") or Path(__file__).resolve().parent.parent / "data"))
    parser.add_argument("--open", action="store_true", help="启动后打开默认浏览器")
    backups = parser.add_mutually_exclusive_group()
    backups.add_argument("--backup", type=Path, metavar="ZIP", help="关闭审稿台后，将数据目录备份为 ZIP")
    backups.add_argument("--verify-backup", type=Path, metavar="ZIP", help="核对备份中的文件和校验值")
    backups.add_argument("--restore", type=Path, metavar="ZIP", help="将备份恢复到 --data-dir 指定的新目录")
    args = parser.parse_args()
    if args.backup or args.verify_backup or args.restore:
        try:
            backup_command(args)
        except BackupError as error:
            parser.exit(1, f"{error}\n")
        except FileExistsError:
            parser.exit(1, "备份文件已存在，请换一个文件名。\n")
        except FileNotFoundError:
            parser.exit(1, "找不到备份文件或目标文件夹，请检查路径。\n")
        except (sqlite3.Error, OSError) as error:
            if isinstance(error, BlockingIOError) or getattr(error, "winerror", None) == 33:
                parser.exit(1, "请先关闭正在使用该数据目录的 ReviewDesk，再执行备份。\n")
            parser.exit(1, "备份或恢复失败，请检查目录权限、磁盘空间和数据库。\n")
        return
    if not 1 <= args.port <= 65535:
        parser.error("端口必须在 1 到 65535 之间。")
    url = f"http://127.0.0.1:{args.port}/"
    try:
        with workspace_lock(args.data_dir / ".running.lock"):
            if args.open:
                Thread(target=open_when_ready, args=(url,), daemon=True).start()
            print(f"ReviewDesk  ·  {url}", flush=True)
            uvicorn.run(create_app(args.data_dir), host="127.0.0.1", port=args.port,
                        access_log=False, server_header=False, proxy_headers=False)
    except BlockingIOError:
        if args.open:
            webbrowser.open(url)
        parser.exit(1, f"该数据目录已有审稿台在运行。可打开 {url} 或使用另一个数据目录。\n")
    except OSError as error:
        if getattr(error, "winerror", None) == 33 or error.errno in {13, 36}:
            if args.open:
                webbrowser.open(url)
            parser.exit(1, f"无法锁定数据目录。若审稿台已运行，可打开 {url}\n")
        raise


if __name__ == "__main__":
    main()
