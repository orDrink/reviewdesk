"""Optional local OCR in a separate interpreter, with no model credentials or file paths sent."""
import base64
from concurrent.futures import ThreadPoolExecutor, TimeoutError
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock
import time

from . import pdf_reading


MAX_REGIONS = 80
MAX_OCR_SECONDS = 180
WORKER = Path(__file__).with_name("ocr_worker.py")
_spawn_lock = Lock()


def default_profile():
    if os.name == "nt" and os.getenv("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "ReviewDesk"
    return None


def interpreter(profile=None):
    custom = os.getenv("REVIEWDESK_OCR_PYTHON")
    if custom:
        path = Path(custom)
    else:
        root = profile or default_profile()
        if not root or not WORKER.is_file():
            return None
        try:
            name = (root / "ocr" / "active").read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            name = ""
        if re.fullmatch(r"runtime-[a-f0-9]{32}", name):
            directory = root / "ocr" / name
            if all((directory / file).is_file() for file in (
                    "python.exe", "python312._pth", "python312.dll", "ready",
                    "packages/rapid_latex_ocr/models/image_resizer.onnx",
                    "packages/rapid_latex_ocr/models/decoder.onnx",
                    "packages/rapid_latex_ocr/models/tokenizer.json",
                    "packages/rapid_latex_ocr/models/encoder.onnx",
                    "packages/rapidocr_onnxruntime/models/ch_PP-OCRv4_det_infer.onnx",
                    "packages/rapidocr_onnxruntime/models/ch_PP-OCRv4_rec_infer.onnx",
                    "packages/rapidocr_onnxruntime/models/ch_ppocr_mobile_v2.0_cls_infer.onnx",
                    "packages/rapidocr_onnxruntime/__init__.py")):
                return directory / "python.exe"
        path = root / "ocr-v1/Scripts/python.exe"
        if not (path.parent.parent / "ready").is_file():
            return None
    return path if path.is_absolute() and path.is_file() and WORKER.is_file() else None


class Reader:
    def __init__(self, python):
        self.python = python
        self.process = None
        self.pool = ThreadPoolExecutor(max_workers=1)

    def _exchange(self, kind, png):
        message = json.dumps({"kind": kind, "png": base64.b64encode(png).decode("ascii")})
        self.process.stdin.write(message.encode() + b"\n")
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline(800_000))["text"].strip()

    def recognize(self, kind, png, check_cancelled, deadline):
        if self.process is None:
            env = {k: v for k, v in os.environ.items() if k.upper() in {
                "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "LOCALAPPDATA", "USERPROFILE", "HOME"}}
            env["HF_HUB_OFFLINE"] = "1"
            # Do not inherit PyInstaller's private DLL search directory in system Python.
            with _spawn_lock:
                bundle = getattr(sys, "_MEIPASS", None) if os.name == "nt" else None
                if bundle:
                    import ctypes
                    ctypes.windll.kernel32.SetDllDirectoryW(None)
                try:
                    self.process = subprocess.Popen(
                        [str(self.python), "-I", "-B", "-X", "utf8", str(WORKER)], env=env, cwd=self.python.parent,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    )
                finally:
                    if bundle:
                        ctypes.windll.kernel32.SetDllDirectoryW(bundle)
        future = self.pool.submit(self._exchange, kind, png)
        while not future.done():
            check_cancelled()
            if time.monotonic() > deadline:
                raise TimeoutError
            try:
                future.result(timeout=.2)
            except TimeoutError:
                continue
        return future.result()

    def close(self):
        if self.process:
            self.process.kill()
            self.process.wait()
        self.pool.shutdown()
        if self.process:
            self.process.stdin.close()
            self.process.stdout.close()


def enhance(pages, coverage, regions, render, check_cancelled, progress=None, *, profile=None):
    """Run between PDF calls, leaving the MuPDF thread free while inference runs."""
    if not regions:
        return
    python = interpreter(profile)
    if not python:
        coverage["ocr_unavailable"] = True
        return
    reader = Reader(python)
    deadline = time.monotonic() + MAX_OCR_SECONDS
    count = 0
    remaining = pdf_reading.MAX_TEXT_CHARS - coverage["extracted_chars"]
    failed, scans, formulas = set(), [], []
    try:
        for number, areas in regions.items():
            check_cancelled()
            if progress:
                progress(f"本地 OCR 识别第 {number} 页")
            page = pages[number - 1]
            for kind, clip, tag in areas:
                check_cancelled()
                if count >= MAX_REGIONS or time.monotonic() >= deadline or remaining <= 0:
                    failed.add(number)
                    break
                count += 1
                try:
                    text = reader.recognize(kind, render(number, clip), check_cancelled,
                                            min(deadline, time.monotonic() + 35))
                except (OSError, ValueError, KeyError, RuntimeError) as error:
                    failed.add(number)
                    # A broken pipe or timeout invalidates the request/response stream.
                    if isinstance(error, OSError) or reader.process is None or reader.process.poll() is not None:
                        count = MAX_REGIONS
                    continue
                if kind == "formula":
                    text, _, other = text.partition("\n")
                    if not 3 <= len(text) <= 1200 or not re.search(r"[=<>+\-_^]|\\(?:frac|sum|int|sqrt|le|ge)", text):
                        failed.add(number)
                        continue
                    if _tokens(text) != _tokens(other):
                        failed.add(number)
                        formulas.append({"page": number, "label": tag, "latex": text, "conflict": True})
                        continue
                    addition = f"\n[Formula OCR {tag}, unverified] {text}"
                else:
                    if len(text) < 12:
                        failed.add(number)
                        continue
                    addition = "\n[Page OCR, unverified]\n" + text
                if len(addition) > remaining:
                    failed.add(number)
                    break
                page["text"] += addition
                remaining -= len(addition)
                if kind == "formula":
                    formulas.append({"page": number, "label": tag, "latex": text})
                else:
                    scans.append(number)
    finally:
        reader.close()
    coverage.update(ocr_pages=scans, formula_ocr=formulas, ocr_failed_pages=sorted(failed),
                    extracted_chars=pdf_reading.MAX_TEXT_CHARS - remaining)


def _tokens(latex):
    # Ignore purely cosmetic grouping around a command, retain grouping in powers.
    latex = re.sub(r"\\(?:left|right)\b|\s+", "", latex)
    return re.sub(r"\{(\\(?:frac\{[^{}]+\}|hat)\{[^{}]+\})\}", r"\1", latex)

