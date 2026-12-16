"""Offline fixtures for the per-user OCR installer. Never run a downloaded executable."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

from reviewdesk import local_ocr, ocr_install as ocr
from reviewdesk.app import create_app


def archive(*names):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as bundle:
        for name in names:
            bundle.writestr(name, b"fixture")
    return buffer.getvalue()


def response(contents):
    stream = BytesIO(contents)
    stream.headers = {"Content-Length": str(len(contents))}
    stream.status = 200
    return stream


class ComponentTest(unittest.TestCase):
    def setUp(self):
        self.profile = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, REVIEWDESK_OCR_PYTHON=""))
        self.enterContext(patch.object(ocr, "sys", SimpleNamespace(platform="win32", maxsize=2**63 - 1)))
        self.enterContext(patch.object(ocr.shutil, "disk_usage", return_value=SimpleNamespace(free=2**32)))
        self.probe = self.enterContext(patch.object(ocr, "_probe"))
        self.manager = ocr.OCRManager(self.profile)
        self.files = {
            "https://www.python.org/fixture.zip": archive("python.exe", "python312.dll", "python312._pth"),
            "https://files.pythonhosted.org/fixture.whl": archive(
                "rapidocr_onnxruntime/__init__.py",
                "rapidocr_onnxruntime/models/ch_PP-OCRv4_det_infer.onnx",
                "rapidocr_onnxruntime/models/ch_PP-OCRv4_rec_infer.onnx",
                "rapidocr_onnxruntime/models/ch_ppocr_mobile_v2.0_cls_infer.onnx",
                "ignored.pth", "fixture.data/scripts/ignored"),
            **{"https://github.com/test/" + name: name.encode() for name in sorted(ocr.MODEL_FILES)},
        }

    def use_fixture(self, manager):
        manager._manifest = [dict(url=url, bytes=len(data), sha256=sha256(data).hexdigest())
                             for url, data in self.files.items()]
        manager._request = lambda url: response(self.files[url])

    def finish(self, manager):
        manager._worker.join(5)
        self.assertFalse(manager._worker.is_alive())
        return manager.status()

    def test_manifest_and_redirects(self):
        entries = self.manager._manifest
        self.assertEqual(len(entries), len({i["sha256"] for i in entries}))
        for item in entries:
            ocr._validate_url(item["url"])
            self.assertRegex(item["sha256"], r"^[a-f0-9]{64}$")
            self.assertGreater(item["bytes"], 0)
        self.assertTrue(ocr.MODEL_FILES <= {i["url"].split("/")[-1] for i in entries})
        for url in ("http://github.com/a", "https://evil.github.com/a", "https://localhost/b",
                    "https://github.com:8443/a", "https://test@github.com/sample"):
            with self.assertRaises(ocr.InstallError):
                ocr._Redirect().redirect_request(None, None, 302, "", {}, url)

    def test_api_install_restart_and_repair(self):
        app = create_app(self.profile / "library", start_mail=False, workspace_profile=self.profile)
        manager = app.state.desk.ocr
        self.use_fixture(manager)
        with TestClient(app, base_url="http://127.0.0.1") as client:
            self.assertEqual(client.get("/api/ocr").json()["state"], "idle")
            self.assertEqual(client.post("/api/ocr/check").status_code, 400)
            self.assertEqual(client.post("/api/ocr/install", headers={"Origin": "https://example.org"}).status_code, 403)
            self.assertEqual(client.post("/api/ocr/install").status_code, 202)
            self.assertEqual(self.finish(manager)["state"], "ready")
            self.assertTrue(client.get("/api/settings").json()["local_ocr_available"])
            self.assertEqual(ocr.OCRManager(self.profile).status()["source"], "managed")
            old = local_ocr.interpreter(self.profile)
            self.assertFalse((old.parent / "packages/ignored.pth").exists())
            self.assertFalse((old.parent / "packages/fixture.data").exists())
            self.assertFalse(list((manager.root / "cache").iterdir()))
            self.probe.side_effect = ocr.InstallError("fixture")
            self.assertEqual(client.post("/api/ocr/check").status_code, 202)
            self.assertFalse(self.finish(manager)["available"])
            self.assertEqual(client.post("/api/ocr/install").status_code, 202)
            self.assertEqual(self.finish(manager)["state"], "error")
            self.assertEqual(local_ocr.interpreter(self.profile), old)
            self.probe.side_effect = None
            client.post("/api/ocr/install")
            self.assertTrue(self.finish(manager)["available"])
            new = local_ocr.interpreter(self.profile)
            self.assertNotEqual(new, old)
            (new.parent / "packages/rapid_latex_ocr/models/tokenizer.json").unlink()
            self.assertFalse(manager.status()["available"])

    def test_cancel_and_resume_only_verified_files(self):
        manager = self.manager
        self.use_fixture(manager)
        waiting, release, calls = Event(), Event(), []

        def download(url):
            calls.append(url)
            if len(calls) == 2:
                waiting.set()
                release.wait(4)
            return response(self.files[url])

        manager._request = download
        manager.start()
        try:
            self.assertTrue(waiting.wait(3))
            worker = manager._worker
            self.assertTrue(manager.start()["busy"])
            self.assertIs(manager._worker, worker)
            self.assertEqual(manager.cancel()["state"], "cancelling")
        finally:
            release.set()
        self.assertEqual(self.finish(manager)["state"], "cancelled")
        cache = manager.root / "cache"
        self.assertEqual([p.name for p in cache.iterdir()], [manager._manifest[0]["sha256"]])
        manager.start()
        self.assertTrue(self.finish(manager)["available"])
        self.assertEqual(calls.count(calls[0]), 1)
        self.assertEqual(calls.count(calls[1]), 2)

    def test_digest_and_archive_checks_precede_activation(self):
        manager = self.manager
        self.use_fixture(manager)
        manager._request = lambda url: response(b"x" * len(self.files[url]))
        manager.start()
        self.assertIn("SHA-256", self.finish(manager)["message"])
        self.assertFalse((manager.root / "active").exists())
        self.files[next(iter(self.files))] = archive("../escaped")
        self.use_fixture(manager)
        manager.start()
        self.assertIn("路径无效", self.finish(manager)["message"])
        self.assertFalse((manager.root / "escaped").exists())
        self.assertFalse(list(manager.root.glob("runtime-*")))
        self.probe.assert_not_called()

    def test_legacy_and_custom_are_reused(self):
        legacy = self.profile / "ocr-v1"
        (legacy / "Scripts").mkdir(parents=True)
        (legacy / "Scripts/python.exe").touch()
        self.assertFalse(self.manager.status()["available"])
        (legacy / "ready").touch()
        self.assertEqual(self.manager.start()["source"], "legacy")
        self.assertIsNone(self.manager._worker)
        os.environ["REVIEWDESK_OCR_PYTHON"] = str(self.profile / "custom.exe")
        self.assertFalse(self.manager.status()["supported"])
        with self.assertRaises(ocr.InstallError):
            self.manager.start()
        (self.profile / "custom.exe").touch()
        self.assertEqual(self.manager.start()["source"], "custom")
        self.assertIsNone(self.manager._worker)

