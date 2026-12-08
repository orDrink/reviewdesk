"""Launch the browser-based local workspace."""

import argparse
import os
import time
import webbrowser
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from urllib.request import ProxyHandler, build_opener

import uvicorn

from .app import create_app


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


def main():
    parser = argparse.ArgumentParser(description="ReviewDesk 审稿台")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path,
                        default=Path(os.environ.get("REVIEWDESK_DATA_DIR") or Path(__file__).resolve().parent.parent / "data"))
    parser.add_argument("--open", action="store_true", help="启动后打开默认浏览器")
    args = parser.parse_args()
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
