from hashlib import sha256
from http.client import IncompleteRead
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from urllib.error import URLError
from urllib.request import Request

from reviewdesk.updates import (CHECKSUM_NAME, INSTALLER_NAME, LATEST_API, REPOSITORY, UpdateError, UpdateManager,
                                _GithubRedirect)


INSTALLER = b"MZ" + b"test update data" * 50
INSTALLER_HASH = sha256(INSTALLER).hexdigest()
VERSION = "0.1.10"
RELEASE_URL = f"{REPOSITORY}/releases/download/v{VERSION}"
INSTALLER_URL = f"{RELEASE_URL}/{INSTALLER_NAME}"
CHECKSUM_URL = f"{RELEASE_URL}/{CHECKSUM_NAME}"
CHECKSUM = f"{INSTALLER_HASH}  {INSTALLER_NAME}\n".encode()


class Response(BytesIO):
    status = 200

    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


def release(version=VERSION, *, checksum=CHECKSUM, prerelease=False, draft=False):
    return {"tag_name": "v" + version, "draft": draft, "prerelease": prerelease, "assets": [
        {"name": name, "state": "uploaded", "size": len(data), "digest": "sha256:" + sha256(data).hexdigest(),
         "browser_download_url": f"{REPOSITORY}/releases/download/v{version}/{name}"}
        for name, data in ((INSTALLER_NAME, INSTALLER), (CHECKSUM_NAME, checksum))
    ]}


class UpdatesTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.profile = Path(temporary.name)
        self.calls = []
        self.fixture = {LATEST_API: json.dumps(release()).encode(), CHECKSUM_URL: CHECKSUM, INSTALLER_URL: INSTALLER}

    def manager(self, current="0.1.9", transport=None):
        update = UpdateManager(self.profile, current, transport=transport or self.request)
        self.addCleanup(update.close)
        return update

    def request(self, url, timeout):
        self.assertGreater(timeout, 0)
        self.calls.append(url)
        return Response(self.fixture[url])

    def settled(self, update, state):
        worker = update._worker
        self.assertIsNotNone(worker)
        worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        status = update.status()
        self.assertEqual(status["state"], state, status["message"])
        return status

    def test_check_manual_download_and_verify_again_before_install(self):
        update = self.manager()
        self.assertEqual(update.status()["state"], "idle")
        with self.assertRaises(UpdateError):
            update.prepare_install()
        update.start_check()
        found = self.settled(update, "available")
        self.assertEqual(found["latest_version"], VERSION)
        self.assertTrue(found["checked_at"])
        self.assertEqual(self.calls, [LATEST_API])
        update.start_download()
        status = self.settled(update, "ready")
        self.assertEqual(status["downloaded_bytes"], len(INSTALLER))
        self.assertEqual(status["total_bytes"], len(INSTALLER))
        self.assertEqual(self.calls, [LATEST_API, CHECKSUM_URL, INSTALLER_URL])
        path, expected = update.prepare_install()
        self.assertEqual(path.read_bytes(), INSTALLER)
        self.assertEqual(expected, INSTALLER_HASH)
        self.assertEqual(path.parent, self.profile.resolve() / "updates")
        path.write_bytes(INSTALLER[:-1] + b"?")
        with self.assertRaisesRegex(UpdateError, "校验失败"):
            update.prepare_install()
        self.assertEqual(update.status()["state"], "error")

    def test_current_older_draft_and_prerelease_are_not_downloaded(self):
        for current, offered in ((VERSION, release()), ("0.2.0", release()),
                                 ("0.1.9", release(prerelease=True)), ("0.1.9", release(draft=True))):
            with self.subTest(current=current, offered=offered["tag_name"], preview=offered["prerelease"]):
                self.calls.clear()
                self.fixture[LATEST_API] = json.dumps(offered).encode()
                update = self.manager(current)
                update.start_check(auto_download=True)
                status = self.settled(update, "current")
                if current == "0.2.0":
                    self.assertEqual(status["message"], "GitHub 暂无比当前版本更新的正式版。")
                self.assertEqual(self.calls, [LATEST_API])
                with self.assertRaises(UpdateError):
                    update.start_download()

    def test_mismatched_sidecar_blocks_installer_fetch(self):
        bad_sidecar = CHECKSUM.replace(INSTALLER_HASH.encode(), b"0" * 64)
        self.fixture[LATEST_API] = json.dumps(release(checksum=bad_sidecar)).encode()
        self.fixture[CHECKSUM_URL] = bad_sidecar
        update = self.manager()
        update.start_check(auto_download=True)
        self.settled(update, "error")
        self.assertEqual(self.calls, [LATEST_API, CHECKSUM_URL])
        self.assertFalse(update.directory.exists())

    def test_hash_mismatch_leaves_no_partial_installer_and_can_retry(self):
        self.fixture[INSTALLER_URL] = INSTALLER[:-1] + b"?"
        update = self.manager()
        update.start_check(auto_download=True)
        failed = self.settled(update, "error")
        self.assertEqual(failed["latest_version"], VERSION)
        self.assertEqual(list(update.directory.iterdir()), [])
        self.fixture[INSTALLER_URL] = INSTALLER
        update.start_download()
        self.settled(update, "ready")

    def test_incomplete_download_goes_to_error_and_removes_partial_file(self):
        class BrokenResponse(Response):
            def read1(self, _length):
                raise IncompleteRead(b"MZ")

        def request(url, timeout):
            if url == INSTALLER_URL:
                return BrokenResponse(INSTALLER)
            return self.request(url, timeout)

        update = self.manager(transport=request)
        update.start_check(auto_download=True)
        self.settled(update, "error")
        self.assertEqual(list(update.directory.iterdir()), [])

    def test_one_transient_metadata_connection_failure_is_retried(self):
        first = True

        def request(url, timeout):
            nonlocal first
            if first:
                first = False
                raise URLError("synthetic connection reset")
            return self.request(url, timeout)

        update = self.manager(transport=request)
        update.start_check()
        self.settled(update, "available")
        self.assertEqual(self.calls, [LATEST_API])

    def test_cached_installer_reuses_trusted_digest_after_restart(self):
        initial = self.manager()
        initial.start_check(auto_download=True)
        self.settled(initial, "ready")
        path, expected = initial.prepare_install()
        initial.close()
        self.calls.clear()
        again = self.manager()
        again.start_check(auto_download=True)
        self.settled(again, "ready")
        self.assertEqual(self.calls, [LATEST_API, CHECKSUM_URL])
        self.assertEqual(again.prepare_install(), (path, expected))

    def test_official_repository_and_asset_digest_are_required(self):
        for version, key, value in ((VERSION, "browser_download_url", "https://example.test/fake.exe"),
                                    (VERSION, "digest", None), ("00.1.11", "size", len(INSTALLER))):
            with self.subTest(version=version, key=key):
                self.calls.clear()
                record = release(version)
                record["assets"][0][key] = value
                self.fixture[LATEST_API] = json.dumps(record).encode()
                update = self.manager()
                update.start_check(auto_download=True)
                self.settled(update, "error")
                self.assertEqual(self.calls, [LATEST_API])

    def test_redirect_rejects_untrusted_domains_ports_and_http(self):
        guard = _GithubRedirect({"github.com", "release-assets.githubusercontent.com"})
        origin = Request(INSTALLER_URL)
        for blocked in ("https://github.com.bad.test/update", "https://github.com@bad.test/update",
                        "http://github.com/update", "https://github.com:81/update", "https://192.168.1.1/update"):
            with self.subTest(url=blocked), self.assertRaises(UpdateError):
                guard.redirect_request(origin, None, 302, "Found", {}, blocked)
        allowed = "https://release-assets.githubusercontent.com/github-production-release-asset/example?auth=signed"
        self.assertEqual(guard.redirect_request(origin, None, 302, "Found", {}, allowed).full_url, allowed)

    def test_concurrent_checks_share_one_worker(self):
        reached, continue_check = Event(), Event()

        def request(url, timeout):
            reached.set()
            if not continue_check.wait(2):
                raise UpdateError("测试超时。")
            return self.request(url, timeout)

        update = self.manager(transport=request)
        try:
            update.start_check()
            self.assertTrue(reached.wait(1))
            self.assertEqual(update.start_check(auto_download=True)["state"], "checking")
        finally:
            continue_check.set()
        self.settled(update, "available")
        self.assertEqual(self.calls, [LATEST_API])


if __name__ == "__main__":
    unittest.main()
