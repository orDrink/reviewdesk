"""List and import explicitly selected PDFs from a local directory."""

import base64
import hashlib
import heapq
import hmac
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_bytes

from .storage_imports import MAX_FILE_BYTES


LIST_LIMIT = 200


class InboxChanged(ValueError):
    pass


def _revision(info: os.stat_result) -> tuple:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _plain_file(info: os.stat_result) -> bool:
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISREG(info.st_mode) and not attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT


class PdfInbox:
    def __init__(self, state, default_path: Path):
        self.state = state
        self.default_path = default_path
        self._key = token_bytes(32)

    def settings(self) -> dict:
        return {"path": self.state.inbox_path() or str(self.default_path),
                "default_path": str(self.default_path)}

    def configure(self, value: str) -> dict:
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1].strip()
        if not value:
            self.state.set_inbox_path("")
            return self.settings()
        if "\x00" in value or len(value) > 2048:
            raise ValueError("收件文件夹路径无效。")
        try:
            path = Path(value).expanduser()
            if not path.is_absolute() or str(path).startswith("\\\\"):
                raise ValueError("请输入本机文件夹的绝对路径，例如 D:\\审稿PDF。")
            path = path.resolve(strict=True)
            if str(path).startswith("\\\\") or not path.is_dir():
                raise ValueError("收件路径须为本机文件夹。")
            with os.scandir(path):
                pass
        except (OSError, RuntimeError) as error:
            raise ValueError("无法读取这个文件夹。请检查路径和访问权限。") from error
        self.state.set_inbox_path(str(path))
        return self.settings()

    def _directory(self) -> tuple[Path, tuple]:
        configured = self.state.inbox_path()
        folder = Path(configured) if configured else self.default_path
        try:
            if not configured:
                folder.mkdir(parents=True, exist_ok=True)
            if folder.resolve(strict=True) != folder:
                raise InboxChanged("收件文件夹位置发生变化，请在设置中重新保存路径。")
            stat_result = folder.stat()
            if not stat.S_ISDIR(stat_result.st_mode):
                raise InboxChanged("当前收件路径不是文件夹，请检查设置。")
        except (OSError, RuntimeError) as error:
            raise InboxChanged("无法读取收件文件夹，请检查文件夹路径和权限。") from error
        return folder, (stat_result.st_dev, stat_result.st_ino)

    def _tag(self, folder: Path, identity: tuple, name: str, info: os.stat_result) -> str:
        data = repr((str(folder), identity, name, _revision(info))).encode("utf-8", errors="surrogatepass")
        return hmac.new(self._key, data, hashlib.sha256).hexdigest()

    def files(self, query: str = "") -> dict:
        folder, identity = self._directory()
        needle = query.strip().casefold()
        try:
            with os.scandir(folder) as entries:
                def entries_by_revision():
                    for entry in entries:
                        if Path(entry.name).suffix.casefold() != ".pdf" or needle not in entry.name.casefold():
                            continue
                        try:
                            # Windows DirEntry.stat can omit the device and file identity.
                            info = os.lstat(entry.path)
                        except FileNotFoundError:
                            continue
                        if _plain_file(info):
                            yield entry.name, info

                newest = heapq.nlargest(LIST_LIMIT + 1, entries_by_revision(),
                                         key=lambda item: (item[1].st_mtime_ns, item[0].casefold()))
        except OSError as error:
            raise InboxChanged("无法读取收件文件夹，请检查文件夹路径和权限。") from error

        files = []
        for name, info in newest[:LIST_LIMIT]:
            name_code = base64.urlsafe_b64encode(name.encode("utf-8", errors="surrogatepass")).decode("ascii")
            files.append({"name": name, "size": info.st_size,
                          "modified_at": datetime.fromtimestamp(info.st_mtime, tz=timezone.utc).isoformat(),
                          "token": f"{name_code}.{self._tag(folder, identity, name, info)}"})
        return {"path": str(folder), "files": files, "truncated": len(newest) > LIST_LIMIT}

    def read(self, tokens: list[str], remaining: int) -> list[tuple[str, bytes]]:
        if not tokens:
            return []
        folder, identity = self._directory()
        result = []
        for token in dict.fromkeys(tokens):
            name_code, dot, expected = token.partition(".")
            try:
                name = base64.b64decode(name_code, altchars=b"-_", validate=True).decode("utf-8", errors="surrogatepass")
            except ValueError:
                name = ""
            if (not dot or len(expected) != 64 or not expected.isascii() or not name or any(char in name for char in "\\/:\x00")
                    or Path(name).suffix.casefold() != ".pdf"):
                raise ValueError("收件文件选择无效，请刷新列表后重试。")
            file = folder / name
            try:
                info = file.lstat()
                if not _plain_file(info) or not hmac.compare_digest(expected, self._tag(folder, identity, name, info)):
                    raise InboxChanged("选中的 PDF 已更改，请刷新收件列表后重新选择。")
                if not info.st_size:
                    raise ValueError(f"{name} 是空文件，请等待下载结束后重试。")
                if info.st_size > MAX_FILE_BYTES:
                    raise ValueError(f"{name} 超过单文件 100 MB 的导入上限。")
                if info.st_size > remaining:
                    raise ValueError("导入文件合计超过 150 MB。")
                with file.open("rb") as stream:
                    if _revision(os.fstat(stream.fileno())) != _revision(info):
                        raise InboxChanged("选中的 PDF 已更改，请刷新收件列表后重新选择。")
                    content = stream.read(info.st_size + 1)
                    if len(content) != info.st_size or _revision(os.fstat(stream.fileno())) != _revision(info):
                        raise InboxChanged("PDF 仍在下载或已被修改，请刷新后重试。")
            except OSError as error:
                raise InboxChanged("无法读取选中的 PDF，请刷新收件列表后重试。") from error
            result.append((name, content))
            remaining -= len(content)
        if self._directory() != (folder, identity):
            raise InboxChanged("收件文件夹已更改，请重新选择 PDF。")
        return result
