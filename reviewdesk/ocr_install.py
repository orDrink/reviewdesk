"""Per-user Windows OCR runtime. Only fetch pinned archives, never execute a package installer."""
from hashlib import file_digest, sha256
from http.client import HTTPException
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import sys
from tempfile import NamedTemporaryFile
from threading import Event, Lock, Thread
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from . import local_ocr


MANIFEST = Path(__file__).with_name("ocr_windows.json")
HOSTS = {"www.python.org", "files.pythonhosted.org", "github.com", "release-assets.githubusercontent.com",
         "objects.githubusercontent.com", "github-releases.githubusercontent.com"}
MODEL_FILES = {"image_resizer.onnx", "encoder.onnx", "decoder.onnx", "tokenizer.json"}
BUSY = {"preparing", "downloading", "extracting", "checking", "cancelling"}
CHUNK = 256 * 1024


class InstallError(ValueError):
    pass


class Cancelled(Exception):
    pass


def _validate_url(url):
    target = urlsplit(url)
    if (target.scheme != "https" or target.hostname not in HOSTS or target.port not in (443, None)
            or target.username is not None or target.password is not None or target.fragment):
        raise InstallError("OCR 下载地址不在允许的来源内。")


class _Redirect(HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _request(url):
    return build_opener(_Redirect()).open(Request(url, headers={
        "User-Agent": "ReviewDesk-OCR", "Accept-Encoding": "identity"}), timeout=25)


def _valid(path, item):
    try:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_size != item["bytes"]
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            return False
        with path.open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest() == item["sha256"]
    except OSError:
        return False


def _extract(archive, folder, check):
    # Pinned wheels are purelib or platlib archives. No entry point scripts, .pth
    # hooks or .data payloads are needed by the two inference engines.
    with ZipFile(archive) as bundle:
        if sum(entry.file_size for entry in bundle.infolist()) > 256 * 1024**2:
            raise InstallError("OCR 压缩包展开大小异常。")
        for entry in bundle.infolist():
            check()
            name = entry.filename
            parts = PurePosixPath(name).parts
            if (not parts or name.startswith("/") or "\\" in name or ":" in name
                    or any(p in (".", "..") or p.endswith((" ", ".")) for p in parts)
                    or stat.S_ISLNK(entry.external_attr >> 16)):
                raise InstallError("OCR 包内路径无效。")
            if entry.is_dir() or parts[0].endswith(".data") or name.endswith(".pth"):
                continue
            path = folder.joinpath(*parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(entry) as source, path.open("xb") as output:
                shutil.copyfileobj(source, output, CHUNK)


def _probe(python, check):
    reader = local_ocr.Reader(python)
    try:
        if reader.recognize("probe", b"", check, monotonic() + 90) != "ready":
            raise InstallError("文字或公式模型无法载入。请修复本地 OCR 组件。")
    except Cancelled:
        raise
    except (ValueError, OSError, KeyError, RuntimeError) as exc:
        raise InstallError("OCR 运行环境自检未通过。请确认磁盘空间充足后重试。") from exc
    finally:
        reader.close()


class OCRManager:
    def __init__(self, profile=None, *, transport=None):
        self.profile = Path(profile).resolve() if profile else local_ocr.default_profile()
        self.root = self.profile / "ocr" if self.profile else None
        self._request = transport or _request
        self._cancel = Event()
        self._lock = Lock()
        self._worker = None
        self._closed = False
        self._failed_python = None
        self._manifest = json.loads(MANIFEST.read_text(encoding="utf8"))
        self._total = sum(i["bytes"] for i in self._manifest)
        self._data = dict(state="idle", downloaded_bytes=0, total_bytes=self._total, message="")

    def _snapshot(self):
        data = self._data.copy()
        python = local_ocr.interpreter(self.profile)
        custom = bool(os.getenv("REVIEWDESK_OCR_PYTHON"))
        supported = bool(self.root and sys.platform == "win32" and sys.maxsize > 2**32 and not custom)
        available = bool(python and python != self._failed_python)
        source = ("custom" if custom else "managed" if python and self.root in python.parents
                  else "legacy" if python else "")
        data.update(available=available, supported=supported, source=source, busy=data["state"] in BUSY)
        if data["state"] in ("idle", "ready"):
            if available:
                data.update(state="ready", message="本地 OCR 已就绪，翻译和审稿时将默认补读扫描页及图片公式。")
            elif custom:
                data.update(state="error", message="请检查 REVIEWDESK_OCR_PYTHON，移除该设置后可使用内置安装。")
            elif supported:
                data.update(state="idle", message="可直接安装独立运行环境和模型，无需预装 Python。")
            else:
                data.update(state="unsupported", message="一键安装适用于 Windows x64。可通过 REVIEWDESK_OCR_PYTHON 指定已有环境。")
        return data

    def status(self):
        with self._lock:
            return self._snapshot()

    def start(self, *, verify=False):
        with self._lock:
            if self._closed:
                raise InstallError("OCR 组件管理器正在关闭。")
            current = self._snapshot()
            if current["busy"]:
                return current
            python = local_ocr.interpreter(self.profile)
            if verify:
                if not python:
                    raise InstallError("尚未安装可用的 OCR 组件。")
            elif current["available"]:
                return current
            elif not current["supported"]:
                raise InstallError(current["message"])
            self._cancel.clear()
            self._data.update(state="checking" if verify else "preparing", downloaded_bytes=0,
                              message="正在加载文字和公式模型…" if verify else "正在检查磁盘空间和下载缓存…")
            self._worker = Thread(target=self._run, args=(python if verify else None,),
                                  name="reviewdesk-ocr-install", daemon=True)
            self._worker.start()
            return self._snapshot()

    def cancel(self):
        with self._lock:
            if self._data["state"] in BUSY:
                self._cancel.set()
                self._data.update(state="cancelling", message="正在取消…")
            return self._snapshot()

    def close(self):
        with self._lock:
            self._closed = True
            self._cancel.set()

    def _check(self):
        if self._cancel.is_set():
            raise Cancelled

    def _progress(self, **values):
        with self._lock:
            self._check()
            self._data.update(values)

    def _run(self, python):
        try:
            if python:
                _probe(python, self._check)
                self._check()
            else:
                self._install()
            phase, message = "ready", ""
        except Cancelled:
            phase = "cancelled"
            message = "已取消自检。" if python else "已取消。再次安装会复用已校验的文件。"
        except InstallError as error:
            phase, message = "error", str(error)
        except (OSError, BadZipFile):
            phase, message = "error", "OCR 文件读写失败，请检查磁盘空间、目录权限后重试。"
        except Exception:
            phase, message = "error", "OCR 安装未完成，请重新尝试。"
        with self._lock:
            if phase == "ready":
                self._failed_python = None
            elif phase == "error" and python:
                self._failed_python = python
                if os.getenv("REVIEWDESK_OCR_PYTHON"):
                    message = "自定义 OCR 自检失败。请检查 REVIEWDESK_OCR_PYTHON 或移除该设置。"
            self._data.update(state=phase, message=message)

    def _fetch(self, item, target, offset):
        url, size = item["url"], item["bytes"]
        _validate_url(url)
        if _valid(target, item):
            self._progress(downloaded_bytes=offset + size)
            return
        for attempt in range(2):
            self._check()
            part = None
            try:
                with self._request(url) as response:
                    length = response.headers.get("Content-Length")
                    if response.status != 200 or length is not None and length != str(size):
                        raise InstallError("OCR 下载文件大小异常，已阻止安装。请检查网络并重试。")
                    count, digest = 0, sha256()
                    with NamedTemporaryFile(dir=target.parent, delete=False, suffix=".part") as stream:
                        part = Path(stream.name)
                        deadline = monotonic() + 600
                        while True:
                            self._check()
                            data = response.read(CHUNK)
                            if not data:
                                break
                            count += len(data)
                            if count > size:
                                raise InstallError("OCR 文件超出预期大小，已阻止安装。")
                            if monotonic() > deadline:
                                raise TimeoutError
                            stream.write(data)
                            digest.update(data)
                            self._progress(downloaded_bytes=offset + count)
                    if count != size or digest.hexdigest() != item["sha256"]:
                        raise InstallError("OCR 文件 SHA-256 或大小校验失败，已阻止安装。请重新下载。")
                    part.replace(target)
                    return
            except (OSError, HTTPException) as error:
                if isinstance(error, HTTPError):
                    error.close()
                self._check()
                if attempt:
                    raise InstallError(f"无法完成 {urlsplit(url).hostname} 的下载，请检查网络和磁盘后重试。") from error
                self._cancel.wait(1)
            finally:
                if part:
                    part.unlink(missing_ok=True)

    def _install(self):
        root = self.root.resolve()
        cache = root / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(root).free < 1024**3:
            raise InstallError("安装本地 OCR 需要至少 1 GB 可用磁盘空间。")
        downloaded, archives = 0, []
        for index, item in enumerate(self._manifest, 1):
            name = item["url"].rsplit("/", 1)[-1]
            path = cache / item["sha256"]
            label = "独立运行环境" if name.endswith(".zip") else "公式模型" if name in MODEL_FILES else "识别依赖"
            self._progress(state="downloading", message=f"正在下载并校验{label}（{index}/{len(self._manifest)}）")
            self._fetch(item, path, downloaded)
            archives.append((name, path, item))
            downloaded += item["bytes"]

        self._progress(state="extracting", message="正在解压独立运行环境和识别模型…")
        folder = root / ("runtime-" + uuid4().hex)
        folder.mkdir()
        active = False
        pointer = root / (folder.name + ".tmp")
        try:
            site = folder / "packages"
            for name, path, item in archives:
                self._check()
                if not _valid(path, item):
                    raise InstallError("缓存文件校验失败，请重试。")
                if name in MODEL_FILES:
                    models = site / "rapid_latex_ocr/models"
                    models.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, models / name)
                elif name.endswith(".whl"):
                    _extract(path, site, self._check)
                elif name.endswith(".zip"):
                    _extract(path, folder, self._check)
                else:
                    raise InstallError("未知的 OCR 安装文件。")
            (folder / "python312._pth").write_text("python312.zip\n.\npackages\n", encoding="ascii")
            if getattr(sys, "frozen", False):
                runtime = Path(sys._MEIPASS) / "MSVCP140.dll"
                if runtime.is_file():
                    shutil.copyfile(runtime, folder / runtime.name)
            self._progress(state="checking", message="正在自检文字识别和公式识别模型…")
            _probe(folder / "python.exe", self._check)
            (folder / "ready").write_text("1", encoding="ascii")
            pointer.write_text(folder.name, encoding="ascii")
            with self._lock:
                self._check()
                pointer.replace(root / "active")
                active = True
            for _, path, _ in archives:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            pointer.unlink(missing_ok=True)
            if not active and folder.resolve().parent == root and folder.resolve() == folder:
                shutil.rmtree(folder, ignore_errors=True)

