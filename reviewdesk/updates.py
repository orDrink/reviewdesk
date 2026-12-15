"""Check and fetch checksum-verified ReviewDesk releases from GitHub."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile
from threading import Event, Lock, Thread
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import __version__


REPOSITORY = "https://github.com/orDrink/reviewdesk"
LATEST_RELEASE_URL = f"{REPOSITORY}/releases/latest"
LATEST_API = "https://api.github.com/repos/orDrink/reviewdesk/releases/latest"
INSTALLER_NAME = "ReviewDesk-Setup.exe"
CHECKSUM_NAME = "ReviewDesk-Setup.sha256"
_DOWNLOAD_HOSTS = frozenset({"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
                             "github-releases.githubusercontent.com"})
_VERSION = re.compile(r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})")
_DIGEST = re.compile(r"sha256:([0-9a-f]{64})")
_SUM_FILE = re.compile(rb"([0-9a-fA-F]{64})[ \t]+\*?ReviewDesk-Setup\.exe\r?\n?")
_CHUNK = 128 * 1024
_MAX_METADATA = 1024 * 1024
_MAX_INSTALLER = 512 * 1024 * 1024
_MAX_CHECKSUM = 4096
_SOCKET_TIMEOUT = 18
_CHECK_DEADLINE = 40
_DOWNLOAD_DEADLINE = 300


class UpdateError(ValueError):
    """An update could not be safely checked, downloaded, or prepared."""


def _version_order(version):
    match = _VERSION.fullmatch(version) if isinstance(version, str) else None
    return tuple(map(int, match.groups())) if match else None


def _secure_url(url, hosts):
    try:
        parsed = urlsplit(url)
        return (parsed.scheme == "https" and parsed.hostname in hosts and parsed.port in {None, 443}
                and parsed.username is None and parsed.password is None and not parsed.fragment)
    except ValueError:
        return False


class _GithubRedirect(HTTPRedirectHandler):
    max_redirections = 5

    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, request, fp, code, msg, headers, newurl):
        if not _secure_url(newurl, self.hosts):
            raise UpdateError("GitHub 返回了不受支持的更新下载地址。")
        return super().redirect_request(request, fp, code, msg, headers, newurl)


def _request(url, timeout):
    is_api = url == LATEST_API
    hosts = {"api.github.com"} if is_api else _DOWNLOAD_HOSTS
    if not _secure_url(url, hosts):
        raise UpdateError("更新地址不属于 ReviewDesk 的 GitHub 发布渠道。")
    headers = {"User-Agent": f"ReviewDesk/{__version__}", "Accept-Encoding": "identity",
               "Accept": "application/vnd.github+json" if is_api else "application/octet-stream"}
    return build_opener(_GithubRedirect(hosts)).open(Request(url, headers=headers), timeout=timeout)


@dataclass(frozen=True)
class _Asset:
    url: str
    size: int
    digest: str


@dataclass(frozen=True)
class _Release:
    version: str
    installer: _Asset
    checksum: _Asset


def _asset(data, version, name, maximum):
    items = [asset for asset in data if isinstance(asset, dict) and asset.get("name") == name]
    if len(items) != 1:
        raise UpdateError("这个发行版缺少唯一的 Windows 安装包或 SHA-256 校验文件。")
    asset = items[0]
    url = f"{REPOSITORY}/releases/download/v{version}/{name}"
    remote = asset.get("browser_download_url")
    digest = asset.get("digest")
    match = _DIGEST.fullmatch(digest) if isinstance(digest, str) else None
    size = asset.get("size")
    if (not isinstance(remote, str) or remote.casefold() != url.casefold() or not match
            or type(size) is not int or not 0 < size <= maximum or asset.get("state") != "uploaded"):
        raise UpdateError("GitHub 发行附件的地址、长度或 SHA-256 校验值无效。")
    return _Asset(url, size, match[1])


def _plain_path(path, file_type):
    try:
        info = path.lstat()
    except OSError:
        return False
    return file_type(info.st_mode) and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


class UpdateManager:
    """Manage one background check or download, scoped to the desktop profile."""

    def __init__(self, profile: Path, current_version: str = __version__, *, transport=None):
        self.directory = Path(profile).resolve() / "updates"
        current = _version_order(current_version)
        if current is None:
            raise UpdateError("当前 ReviewDesk 版本无法与 GitHub 发行版本比较。")
        self._current = current
        self._request = transport if transport is not None else _request
        self._lock = Lock()
        self._stopped = Event()
        self._worker = None
        self._release = None
        self._status = {"enabled": True, "current_version": current_version, "latest_version": "", "state": "idle",
                        "downloaded_bytes": 0, "total_bytes": 0, "release_url": "", "message": "尚未检查更新。",
                        "checked_at": ""}

    def status(self):
        with self._lock:
            return self._status.copy()

    def start_check(self, auto_download=False):
        with self._lock:
            self._ensure_open()
            if not self._busy():
                self._release = None
                self._status.update(state="checking", latest_version="", release_url="", downloaded_bytes=0,
                                    total_bytes=0, message="正在查询 GitHub 最新发行版…")
                self._launch(self._check, bool(auto_download))
            return self._status.copy()

    def start_download(self):
        with self._lock:
            self._ensure_open()
            if self._busy() or self._status["state"] == "ready":
                return self._status.copy()
            if self._release is None:
                raise UpdateError("请先检查是否有可下载的新版。")
            self._begin_download(self._release)
            self._launch(self._download, self._release)
            return self._status.copy()

    def prepare_install(self) -> tuple[Path, str]:
        with self._lock:
            self._ensure_open()
            release = self._release
            if self._status["state"] != "ready" or release is None or _version_order(release.version) <= self._current:
                raise UpdateError("请先完成更新包下载。")
            path = self._cache_path(release)
            if not self._valid_cache(path, release.installer):
                message = "本地更新包已丢失或校验失败，请重新下载。"
                self._status.update(state="error", message=message)
                raise UpdateError(message)
            return path, release.installer.digest

    def close(self):
        # Desktop shutdown never waits for an in-flight network request.
        self._stopped.set()

    def _busy(self):
        return self._worker is not None and self._worker.is_alive()

    def _ensure_open(self):
        if self._stopped.is_set():
            raise UpdateError("更新服务正在关闭。")

    def _launch(self, method, *args):
        self._worker = Thread(target=self._run, args=(method, args), name="reviewdesk-updates", daemon=True)
        self._worker.start()

    def _run(self, method, args):
        try:
            method(*args)
            return
        except UpdateError as error:
            message = str(error)
        except HTTPError as error:
            limited = (error.code == 429 or (error.code == 403 and error.headers is not None
                       and error.headers.get("X-RateLimit-Remaining") == "0"))
            message = ("本机的 GitHub 访问频率已达上限，请稍后检查。" if limited else
                       "GitHub 暂时无法提供更新资料，请稍后重试。")
        except URLError:
            message = "无法连接 GitHub，请检查网络后重试。"
        except (OSError, HTTPException):
            message = "更新读取失败，请检查网络和本地缓存目录后重试。"
        if not self._stopped.is_set():
            with self._lock:
                if self._status["state"] == "checking":
                    self._status["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                self._status.update(state="error", message=message)

    @contextmanager
    def _response(self, url, expected_size=None):
        # Retry an interrupted connection once, before consuming a response body.
        for attempt in range(2):
            self._ensure_open()
            try:
                response = self._request(url, _SOCKET_TIMEOUT)
            except HTTPError as error:
                error.close()
                if attempt or error.code not in {500, 502, 503, 504}:
                    raise
            except (URLError, OSError, HTTPException):
                if attempt:
                    raise
            else:
                break
            self._stopped.wait(0.5)
        with response:
            if response.status != 200:
                raise UpdateError("GitHub 未返回完整的更新资料。")
            length = response.headers.get("Content-Length")
            if length is not None and expected_size is not None and length != str(expected_size):
                raise UpdateError("下载附件的长度与 GitHub 发行记录不一致。")
            yield response

    def _chunks(self, response, limit, time_limit):
        count = 0
        deadline = monotonic() + time_limit
        while True:
            self._ensure_open()
            if monotonic() >= deadline:
                raise UpdateError("等待 GitHub 更新资料超时，请重试。")
            part = response.read1(min(_CHUNK, limit - count + 1))
            if not part:
                return
            count += len(part)
            if count > limit:
                raise UpdateError("更新资料的长度超过预期。")
            yield part

    def _check(self, auto_download):
        with self._response(LATEST_API) as response:
            message = b"".join(self._chunks(response, _MAX_METADATA, _CHECK_DEADLINE))
        try:
            data = json.loads(message)
        except (UnicodeError, ValueError, RecursionError) as error:
            raise UpdateError("无法读取 GitHub 返回的发行信息。") from error
        if not isinstance(data, dict) or type(data.get("draft")) is not bool or type(data.get("prerelease")) is not bool:
            raise UpdateError("GitHub 的正式发行信息格式无效。")
        checked = datetime.now(timezone.utc).isoformat(timespec="seconds")
        tag = data.get("tag_name")
        version = tag[1:] if isinstance(tag, str) and tag.startswith("v") else ""
        order = _version_order(version)
        if data["draft"] or data["prerelease"]:
            with self._lock:
                self._status.update(state="current", checked_at=checked, message="GitHub 暂无新的正式发行版。")
            return
        if order is None:
            raise UpdateError("GitHub 正式发行的版本号不符合 v数字.数字.数字 格式。")
        if order <= self._current:
            message = "当前版本已是最新。" if order == self._current else "GitHub 暂无比当前版本更新的正式版。"
            with self._lock:
                self._status.update(state="current", checked_at=checked, latest_version=version,
                                    release_url=f"{REPOSITORY}/releases/tag/v{version}", message=message)
            return
        records = data.get("assets")
        if not isinstance(records, list):
            raise UpdateError("GitHub 的发行附件信息无效。")
        release = _Release(version, _asset(records, version, INSTALLER_NAME, _MAX_INSTALLER),
                           _asset(records, version, CHECKSUM_NAME, _MAX_CHECKSUM))
        with self._lock:
            self._release = release
            self._status.update(state="available", checked_at=checked, latest_version=version,
                                release_url=f"{REPOSITORY}/releases/tag/v{version}",
                                total_bytes=release.installer.size, message=f"发现新版 v{version}。")
            if auto_download:
                self._begin_download(release)
        if auto_download:
            self._download(release)

    def _begin_download(self, release):
        self._status.update(state="downloading", downloaded_bytes=0, total_bytes=release.installer.size,
                            message=f"正在下载 v{release.version} 更新包…")

    def _cache_path(self, release):
        return self.directory / f"ReviewDesk-Setup-{release.version}-{release.installer.digest[:12]}.exe"

    def _valid_cache(self, path, expected):
        if not _plain_path(self.directory, stat.S_ISDIR) or not _plain_path(path, stat.S_ISREG):
            return False
        try:
            with path.open("rb") as local:
                if os.fstat(local.fileno()).st_size != expected.size or local.read(2) != b"MZ":
                    return False
                local.seek(0)
                return file_digest(local, "sha256").hexdigest() == expected.digest
        except OSError:
            return False

    def _download(self, release):
        checksum = release.checksum
        with self._response(checksum.url, checksum.size) as response:
            sidecar = b"".join(self._chunks(response, checksum.size, _CHECK_DEADLINE))
        line = _SUM_FILE.fullmatch(sidecar)
        expected = release.installer
        if (len(sidecar) != checksum.size or sha256(sidecar).hexdigest() != checksum.digest or not line
                or line[1].decode("ascii").lower() != expected.digest):
            raise UpdateError("安装包的 SHA-256 校验文件和 GitHub 发行记录不一致。")
        self.directory.mkdir(parents=True, exist_ok=True)
        if not _plain_path(self.directory, stat.S_ISDIR):
            raise UpdateError("更新缓存目录不可用。")
        destination = self._cache_path(release)
        if not self._valid_cache(destination, expected):
            self._store_installer(destination, expected)
        self._ensure_open()
        with self._lock:
            self._status.update(state="ready", downloaded_bytes=expected.size,
                                message="更新包下载并校验完成，可以安装。")

    def _store_installer(self, destination, expected):
        temporary = None
        try:
            with self._response(expected.url, expected.size) as response, NamedTemporaryFile(
                    dir=self.directory, prefix="ReviewDesk-Setup-", suffix=".part", delete=False) as output:
                temporary = Path(output.name)
                digest = sha256()
                count = 0
                magic = b""
                for part in self._chunks(response, expected.size, _DOWNLOAD_DEADLINE):
                    if len(magic) < 2:
                        magic = (magic + part)[:2]
                    output.write(part)
                    digest.update(part)
                    count += len(part)
                    with self._lock:
                        self._status["downloaded_bytes"] = count
                if magic != b"MZ" or count != expected.size or digest.hexdigest() != expected.digest:
                    raise UpdateError("下载的 Windows 安装包未通过长度、文件类型或 SHA-256 校验。")
                output.flush()
                os.fsync(output.fileno())
            self._ensure_open()
            temporary.replace(destination)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
