"""Windows desktop entry point with an embedded WebView2 window."""

from argparse import ArgumentParser
from contextlib import contextmanager
import ctypes
import json
import logging
import os
from pathlib import Path
import socket
import sys
from threading import Thread
from time import monotonic, sleep
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

import uvicorn

from .__main__ import workspace_lock
from .app import WEB, create_app
from .backup import BackupError, create_backup, restore_backup, verify_backup
from .workspace import read_configuration, write_configuration


TITLE = "ReviewDesk 审稿台"
WORKSPACE_DATABASES = ("library.sqlite3", "workflow.sqlite3")
RUNTIME_KEY = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
LOG = logging.getLogger(__name__)
BRIDGE_COMMANDS = {
    "pick_workspace_directory", "pywebviewAsyncCallback", "pywebviewEventHandler",
    "_pywebviewAlert", "console",
}


class DesktopError(RuntimeError):
    pass


def profile_location():
    appdata = os.environ.get("LOCALAPPDATA")
    return (Path(appdata) if appdata else Path.home() / "AppData" / "Local") / "ReviewDesk"


def has_workspace(path):
    return all((path / name).is_file() for name in WORKSPACE_DATABASES)


def _desktop_configuration(profile):
    try:
        return read_configuration(profile / "desktop.json")
    except (OSError, ValueError) as error:
        raise DesktopError("桌面版的稿件库设置无法读取，请从开始菜单打开「选择稿件库」。") from error


def _saved_path(settings, key):
    value = settings.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise DesktopError("桌面版的稿件库目录设置无效，请从开始菜单打开「选择稿件库」。")
    return Path(value).expanduser().resolve()


def _remember_workspace(profile, workspace, *, hard_override=False, choose=False):
    try:
        settings = _desktop_configuration(profile)
    except DesktopError:
        if hard_override:
            return
        if not choose:
            raise
        settings = {}
    if hard_override and settings.get("pending_workspace") is not None:
        return
    updated = {**settings, "workspace": str(workspace)}
    if choose or _saved_path(settings, "pending_workspace") == workspace:
        updated.pop("pending_workspace", None)
    if updated != settings:
        write_configuration(profile / "desktop.json", updated)


def _write_json(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _choose_workspace(default, warning=""):
    import tkinter as tk
    from tkinter import filedialog, messagebox

    window = tk.Tk()
    window.withdraw()
    try:
        use_existing = messagebox.askyesnocancel(
            TITLE, "是否使用已有稿件库？\n\n选「是」来定位原来的数据文件夹。选「否」来使用桌面版默认稿件库。"
            + (f"\n\n{warning}" if warning else ""),
            parent=window,
        )
        if use_existing is None:
            return None
        if not use_existing:
            return default
        candidate = filedialog.askdirectory(
            parent=window, title="选择含 library.sqlite3 和 workflow.sqlite3 的稿件库文件夹", mustexist=True,
        )
        if not candidate:
            return None
        path = Path(candidate)
        if not has_workspace(path):
            raise DesktopError("所选目录缺少稿件库数据库。请选择原项目中的 data 文件夹或完整备份恢复后的目录。")
        return path
    finally:
        window.destroy()


def resolve_workspace(profile, explicit=None, *, choose=False, verify=False, include_pending=True):
    default = profile / "Workspace"
    if explicit is not None:
        return explicit.resolve()
    if choose:
        try:
            has_pending = _desktop_configuration(profile).get("pending_workspace") is not None
            warning = "成功打开所选目录后，会替换之前安排的稿件库切换。" if has_pending else ""
        except DesktopError:
            warning = "原桌面版设置无法读取。成功打开所选目录后，会写入新的设置。"
        selected = _choose_workspace(default, warning)
        return selected.resolve() if selected is not None else None
    if configured_env := os.environ.get("REVIEWDESK_DATA_DIR"):
        return Path(configured_env).expanduser().resolve()
    settings = _desktop_configuration(profile)
    pending = _saved_path(settings, "pending_workspace") if include_pending else None
    if pending is not None:
        if not has_workspace(pending):
            raise DesktopError("待切换的稿件库未找到。请检查磁盘连接，或从开始菜单运行「选择稿件库」。")
        return pending
    previous = _saved_path(settings, "workspace")
    if previous:
        if not has_workspace(previous):
            raise DesktopError("原稿件库未找到。请检查磁盘连接，或从开始菜单运行「选择稿件库」。")
        return previous
    if has_workspace(default) or verify:
        return default
    selected = _choose_workspace(default)
    return selected.resolve() if selected is not None else None


def _registered_runtime():
    import winreg

    for root, access in ((winreg.HKEY_CURRENT_USER, winreg.KEY_READ),
                         (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_READ | winreg.KEY_WOW64_32KEY)):
        try:
            with winreg.OpenKey(root, RUNTIME_KEY, 0, access) as key:
                version, _ = winreg.QueryValueEx(key, "pv")
                if str(version) not in {"", "0.0.0.0"}:
                    return True
        except OSError:
            continue
    return False


def _message(text, flags=0x10):
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags)


@contextmanager
def desktop_server(workspace, *, profile=None, workspace_can_switch=True, self_test=False):
    legacy_inbox = workspace.parent / "待导入PDF"
    inbox_dir = legacy_inbox if workspace.name == "data" and legacy_inbox.is_dir() else None
    app = create_app(workspace, inbox_dir=inbox_dir, start_mail=not self_test,
                     workspace_profile=profile, workspace_can_switch=workspace_can_switch)
    config = uvicorn.Config(app, host="127.0.0.1", port=0, http="h11", ws="none",
                            loop="asyncio", access_log=False, server_header=False,
                            proxy_headers=False, log_config=None, timeout_graceful_shutdown=4)
    server = uvicorn.Server(config)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, name="reviewdesk-desktop-server", daemon=True)
        worker.start()
        try:
            deadline = monotonic() + 15
            while not server.started:
                if not worker.is_alive() or monotonic() >= deadline:
                    raise DesktopError("桌面服务未能启动，请检查稿件库读写权限。")
                sleep(0.03)
            yield url, app.state.desk
        finally:
            server.should_exit = True
            worker.join(timeout=8)


def _verify_server(url, path):
    opener = build_opener(ProxyHandler({}))
    check = {}
    for name, suffix in (("health", "api/health"), ("library", "api/manuscripts"),
                         ("workspace", "api/workspace"), ("preferences", "api/preferences"),
                         ("home", ""), ("script", "assets/app.js"), ("icon", "assets/reviewdesk-icon.svg")):
        with opener.open(url + suffix, timeout=5) as response:
            check[name] = response.status == 200 and bool(response.read(64))
    if not all(check.values()):
        raise DesktopError("桌面版资源或本机接口未通过启动检查。")
    _write_json(path, {"status": "ok", "checks": check})


def _same_web_origin(source, expected_url):
    address = urlsplit(str(source))
    expected = urlsplit(expected_url)
    return (address.scheme, address.netloc) == (expected.scheme, expected.netloc)


def _bridge_message_allowed(source, payload, url):
    try:
        if not _same_web_origin(source, url):
            return False
        message = json.loads(payload)
        return message == "FilesDropped" or (
            isinstance(message, list) and len(message) == 3
            and isinstance(message[0], str) and message[0] in BRIDGE_COMMANDS
        )
    except (TypeError, ValueError):
        return False


@contextmanager
def _restrict_web_messages(url):
    # WebView2 provides the source document independently from the message body.
    # Validate it before pywebview dispatches a native call.
    from webview.platforms.edgechromium import EdgeChrome

    original = EdgeChrome.on_script_notify

    def dispatch(chrome, sender, args):
        if _bridge_message_allowed(args.Source, args.get_WebMessageAsJson(), url):
            original(chrome, sender, args)

    EdgeChrome.on_script_notify = dispatch
    try:
        yield
    finally:
        EdgeChrome.on_script_notify = original


def _pick_directory(window, url, folder_dialog):
    if not _same_web_origin(window.get_current_url(), url):
        return None
    selected = window.create_file_dialog(folder_dialog, allow_multiple=False)
    if not selected or not _same_web_origin(window.get_current_url(), url):
        return None
    return str(selected[0])


def _open_window(url, profile, desk):
    import webview

    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["ALLOW_FILE_URLS"] = False
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    window = webview.create_window(TITLE, url, width=1340, height=900, min_size=(760, 520),
                                   text_select=True, background_color="#f5f6ef")

    def pick_workspace_directory():
        return _pick_directory(window, url, webview.FileDialog.FOLDER)

    window.expose(pick_workspace_directory)

    def before_close():
        with desk.lock:
            active_tasks = bool(desk.events)
        if active_tasks:
            return _message("仍有审稿或翻译任务正在运行。关闭将停止这些任务。要关闭吗？", 0x34) == 6
        return True

    window.events.closing += before_close
    session = profile / "session.json"
    _write_json(session, {"pid": os.getpid(), "url": url, "engine": "edgechromium"})
    icon = WEB / "reviewdesk.ico"
    try:
        with _restrict_web_messages(url):
            webview.start(gui="edgechromium", private_mode=False, storage_path=str(profile / "WebView2"),
                          icon=str(icon) if icon.is_file() else None)
    finally:
        session.unlink(missing_ok=True)


def main():
    parser = ArgumentParser(description=TITLE)
    parser.add_argument("--data-dir", type=Path, help="使用指定稿件库")
    parser.add_argument("--profile-dir", type=Path, help="指定桌面设置与 WebView2 用户数据位置")
    parser.add_argument("--choose-workspace", action="store_true", help="重新选择稿件库")
    parser.add_argument("--self-test", type=Path, metavar="RESULT.json", help="检查本机服务和打包资源后退出")
    backups = parser.add_mutually_exclusive_group()
    backups.add_argument("--backup", type=Path, metavar="ZIP")
    backups.add_argument("--verify-backup", type=Path, metavar="ZIP")
    backups.add_argument("--restore", type=Path, metavar="ZIP")
    args = parser.parse_args()
    profile = (args.profile_dir or profile_location()).resolve()
    profile.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.WARNING, handlers=[logging.FileHandler(profile / "desktop.log", encoding="utf-8")])
    try:
        if args.verify_backup:
            count = verify_backup(args.verify_backup)
            _message(f"备份校验通过，包含 {count} 份原始附件。", 0x40)
            return 0
        if args.restore:
            if not args.data_dir:
                raise DesktopError("请通过 --data-dir 指定尚不存在的恢复目录。")
            count = restore_backup(args.restore, args.data_dir.resolve())
            _message(f"恢复完成，包含 {count} 份原始附件。", 0x40)
            return 0
        if args.backup:
            workspace = resolve_workspace(profile, args.data_dir, choose=args.choose_workspace,
                                          verify=True, include_pending=False)
            if workspace is None:
                return 0
            if not has_workspace(workspace):
                raise DesktopError("找不到可备份的稿件库。")
            with workspace_lock(workspace / ".running.lock"):
                count = create_backup(workspace, args.backup)
            _message(f"备份已保存，包含 {count} 份原始附件。", 0x40)
            return 0
        if not args.self_test and not _registered_runtime():
            raise DesktopError("未检测到 Microsoft Edge WebView2 Runtime。请安装微软的 WebView2 Runtime 后重新启动。")
        with workspace_lock(profile / ".desktop.lock"):
            hard_override = args.data_dir is not None or (
                not args.choose_workspace and bool(os.environ.get("REVIEWDESK_DATA_DIR"))
            )
            workspace = resolve_workspace(profile, args.data_dir, choose=args.choose_workspace,
                                          verify=bool(args.self_test), include_pending=not args.self_test)
            if workspace is None:
                return 0
            with workspace_lock(workspace / ".running.lock"):
                with desktop_server(workspace, profile=profile, workspace_can_switch=not hard_override,
                                    self_test=bool(args.self_test)) as (url, desk):
                    if args.self_test:
                        _verify_server(url, args.self_test)
                    else:
                        _remember_workspace(profile, workspace, hard_override=hard_override, choose=args.choose_workspace)
                        _open_window(url, profile, desk)
        return 0
    except (DesktopError, BackupError) as error:
        details = str(error)
    except OSError as error:
        if isinstance(error, BlockingIOError) or getattr(error, "winerror", None) == 33 or error.errno in {13, 36}:
            details = "该稿件库可能已在运行，或当前目录不可写。请关闭旧的审稿台后重试。"
        else:
            details = "桌面版遇到文件或系统错误。请检查安装目录和稿件库访问权限。"
        LOG.error("Desktop OS failure: %s", type(error).__name__)
    except Exception as error:
        details = "桌面版无法启动。请检查 Microsoft Edge WebView2 Runtime 和安装文件。"
        LOG.error("Desktop startup failed: %s", type(error).__name__)
    if args.self_test:
        _write_json(args.self_test, {"status": "error", "message": details})
    elif sys.platform == "win32":
        _message(details)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
