"""Manage staged workspace changes and per-user preferences."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from . import __version__
from .backup import BackupError, copy_workspace, create_backup, restore_backup, stage_workspace, validate_workspace
from .state import WorkflowState
from .storage import Storage


PREFERENCES = {"landing": "overview", "pdf_zoom": 100, "show_status_bar": True,
               "theme": "navy", "appearance": "system",
               "check_updates_on_start": True, "download_updates_automatically": True}
LANDINGS = ("overview", "library", "deadlines")
PDF_ZOOMS = range(40, 221, 20)


class WorkspaceBusy(ValueError):
    """A conflicting operation already owns the workspace."""


class WorkspaceUnavailable(ValueError):
    """Workspace changes are unavailable for this launch mode."""


def read_configuration(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (UnicodeError, ValueError) as error:
        raise BackupError("无法读取 ReviewDesk 的配置文件。") from error
    if not isinstance(value, dict):
        raise BackupError("ReviewDesk 的配置文件格式无效。")
    return value


def write_configuration(path: Path, value: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", prefix=f".{path.stem}-", suffix=".tmp",
                                dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _preferences(configuration):
    raw = configuration.get("preferences")
    if not isinstance(raw, dict):
        return PREFERENCES.copy()
    landing = raw.get("landing")
    zoom = raw.get("pdf_zoom")
    show_status_bar = raw.get("show_status_bar")
    theme = raw.get("theme")
    appearance = raw.get("appearance")
    check_updates = raw.get("check_updates_on_start")
    auto_download = raw.get("download_updates_automatically")
    return {"landing": landing if landing in LANDINGS else PREFERENCES["landing"],
            "pdf_zoom": zoom if type(zoom) is int and zoom in PDF_ZOOMS else PREFERENCES["pdf_zoom"],
            "show_status_bar": show_status_bar if isinstance(show_status_bar, bool) else PREFERENCES["show_status_bar"],
            "theme": theme if theme in ("navy", "teal", "plum", "amber") else PREFERENCES["theme"],
            "appearance": appearance if appearance in ("system", "light", "dark") else PREFERENCES["appearance"],
            "check_updates_on_start": check_updates if isinstance(check_updates, bool) else PREFERENCES["check_updates_on_start"],
            "download_updates_automatically": auto_download if isinstance(auto_download, bool) else PREFERENCES["download_updates_automatically"]}


class Workspace:
    def __init__(self, desk, directory: Path, profile: Path | None, can_switch: bool):
        self.desk = desk
        self.directory = directory
        self.profile = profile.resolve() if profile is not None else None
        self.can_switch = profile is not None and can_switch
        self.configuration = self.profile / "desktop.json" if self.profile is not None else directory / "preferences.json"
        self.configuration_lock = Lock()
        self.operation_lock = Lock()
        self.request_lock = Lock()
        self.writes = 0
        self.snapshotting = False
        self.updating = False

    @contextmanager
    def write_request(self):
        with self.request_lock:
            if self.updating:
                raise WorkspaceBusy("正在退出以安装更新，请完成安装后再打开审稿台。")
            if self.snapshotting:
                raise WorkspaceBusy("正在备份或复制工作区，请在操作完成后重试。")
            self.writes += 1
        try:
            yield
        finally:
            with self.request_lock:
                self.writes -= 1

    @contextmanager
    def _snapshot(self):
        with self.request_lock:
            if self.updating:
                raise WorkspaceBusy("正在退出以安装更新，请完成安装后再打开审稿台。")
            if self.snapshotting or self.writes:
                raise WorkspaceBusy("工作区正在保存数据，请稍后重试。")
            self.snapshotting = True
        try:
            # A mail scan marks itself running under this lock before writing, and
            # transfers to the PDF thread while running. Do not wait for that scan.
            if not self.desk.mail.lock.acquire(blocking=False):
                raise WorkspaceBusy("邮箱正在同步，请稍后重试。")
            try:
                if self.desk.mail.running or self.desk.mail.requested:
                    raise WorkspaceBusy("邮箱正在同步或排队，请稍后重试。")
                if self.desk.events or self._active_jobs():
                    raise WorkspaceBusy("已有翻译或审稿任务正在运行或排队，请稍后重试。")
                yield
            finally:
                self.desk.mail.lock.release()
        finally:
            with self.request_lock:
                self.snapshotting = False

    @contextmanager
    def _switch(self):
        if not self.can_switch:
            raise WorkspaceUnavailable("当前启动方式的工作区由启动参数指定，请在启动时设置 --data-dir。")
        with self.request_lock:
            if self.updating:
                raise WorkspaceBusy("正在退出以安装更新，请完成安装后再打开审稿台。")
            if not self.operation_lock.acquire(blocking=False):
                raise WorkspaceBusy("正在处理另一项工作区操作，请稍后重试。")
        try:
            yield
        finally:
            self.operation_lock.release()

    def begin_update_install(self):
        """Pause new workspace writes and mail scans after confirming all jobs are idle."""
        with self._snapshot():
            with self.request_lock:
                if not self.operation_lock.acquire(blocking=False):
                    raise WorkspaceBusy("请等稿件库操作完成后再安装更新。")
                self.updating = True
                self.desk.mail.paused = True
                self.operation_lock.release()

        def resume():
            with self.desk.mail.lock, self.request_lock:
                self.updating = False
                self.desk.mail.paused = False
                self.desk.mail.wake.set()

        return resume

    def _active_jobs(self):
        with self.desk.state.connect() as database:
            return database.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('queued', 'running')").fetchone()[0]

    def status(self) -> dict:
        with self.configuration_lock:
            pending = read_configuration(self.configuration).get("pending_workspace") if self.can_switch else None
        with self.desk.library._connect() as database:
            manuscripts, files, final_reviews = database.execute("""
                SELECT (SELECT COUNT(*) FROM manuscripts), (SELECT COUNT(*) FROM files),
                       (SELECT COUNT(*) FROM review_completions)
            """).fetchone()
        mail = self.desk.state.mail_subscription().get("config", {})
        return {"data_dir": str(self.directory),
                "pending_data_dir": pending if isinstance(pending, str) and pending else None,
                "can_switch": self.can_switch,
                "mode": "desktop" if self.profile is not None else "browser",
                "version": __version__,
                "counts": {"manuscripts": manuscripts, "files": files, "final_reviews": final_reviews,
                           "active_jobs": self._active_jobs()},
                "inbox_dir": self.desk.inbox.settings()["path"],
                "mail_enabled": bool(mail.get("enabled"))}

    def preferences(self) -> dict:
        with self.configuration_lock:
            return _preferences(read_configuration(self.configuration))

    def save_preferences(self, changes: dict) -> dict:
        with self.configuration_lock:
            configuration = read_configuration(self.configuration)
            value = {**_preferences(configuration), **changes}
            configuration["preferences"] = value
            write_configuration(self.configuration, configuration)
        return value

    def _pending(self, target: Path | None):
        with self.configuration_lock:
            configuration = read_configuration(self.configuration)
            if target is None:
                if "pending_workspace" not in configuration:
                    return
                configuration.pop("pending_workspace")
            else:
                configuration.setdefault("workspace", str(self.directory))
                configuration["pending_workspace"] = str(target)
            write_configuration(self.configuration, configuration)

    def _destination(self, value: str):
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1].strip()
        if not value or len(value) > 2048 or any(ord(character) < 32 for character in value):
            raise BackupError("请输入有效的本机文件夹绝对路径。")
        try:
            path = Path(value).expanduser()
            if not path.is_absolute() or str(path).startswith(("\\\\", "//")):
                raise BackupError("请输入本机文件夹绝对路径。")
            resolved = path.resolve()
        except (OSError, RuntimeError, ValueError) as error:
            raise BackupError("无法识别目标文件夹，请检查路径。") from error
        if str(resolved).startswith(("\\\\", "//")) or resolved == resolved.parent:
            raise BackupError("请选择本机磁盘上的工作区文件夹。")
        if resolved.is_relative_to(self.directory) or self.directory.is_relative_to(resolved):
            raise BackupError("请选择当前工作区以外的文件夹。")
        if self.profile is not None and self.profile.is_relative_to(resolved):
            raise BackupError("请选择桌面程序配置目录以外的文件夹。")
        return resolved

    def export(self, output: Path):
        with self._snapshot():
            return create_backup(self.directory, output)

    def change_location(self, path: str, action: str) -> dict:
        with self._switch():
            target = self._destination(path)
            if action == "copy":
                with self._snapshot():
                    copy_workspace(self.directory, target)
            elif action == "open":
                validate_workspace(target)
            elif action == "create":
                with stage_workspace(target, allow_empty=True) as stage:
                    Storage(stage)
                    WorkflowState(stage)
                    validate_workspace(stage)
            else:
                raise BackupError("无法识别工作区操作。")
            self._pending(target)
            return self.status()

    def import_backup(self, path: str, source) -> dict:
        with self._switch():
            target = self._destination(path)
            restore_backup(source, target, allow_empty=True)
            self._pending(target)
            return self.status()

    def cancel(self) -> dict:
        with self._switch():
            self._pending(None)
            return self.status()
