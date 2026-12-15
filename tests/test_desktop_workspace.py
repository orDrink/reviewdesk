"""Check that desktop startup reuses the chosen data directory."""

from base64 import b64decode
from contextlib import contextmanager, nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import MagicMock, Mock, patch

from reviewdesk.desktop import (
    DesktopError, _bridge_message_allowed, _launch_update_after_exit, _open_window, _pick_directory,
    has_workspace, main, resolve_workspace,
)
from reviewdesk.state import WorkflowState
from reviewdesk.storage import Storage
from reviewdesk.updates import UpdateError
from reviewdesk.workspace import WorkspaceBusy


class DesktopWorkspaceTest(unittest.TestCase):
    @staticmethod
    def workspace(path):
        path.mkdir()
        (path / "library.sqlite3").touch()
        (path / "workflow.sqlite3").touch()
        return path.resolve()

    def launch(self, profile, arguments=(), *, startup_error=None, expected_config=None):
        starts = []

        @contextmanager
        def serve(workspace, **options):
            starts.append((workspace, options))
            if expected_config is not None:
                self.assertEqual(json.loads((profile / "desktop.json").read_text(encoding="utf-8")), expected_config)
            if startup_error is not None:
                raise startup_error
            yield "http://127.0.0.1:27501/", object()

        with (
            patch("sys.argv", ["ReviewDesk", "--profile-dir", str(profile), *map(str, arguments)]),
            patch.dict("os.environ", {"REVIEWDESK_DATA_DIR": ""}),
            patch("reviewdesk.desktop.logging.FileHandler"),
            patch("reviewdesk.desktop.logging.basicConfig"),
            patch("reviewdesk.desktop._registered_runtime", return_value=True),
            patch("reviewdesk.desktop._message"),
            patch("reviewdesk.desktop._open_window", return_value=None),
            patch("reviewdesk.desktop._verify_server"),
            patch("reviewdesk.desktop.desktop_server", serve),
        ):
            code = main()
        return code, starts

    def test_saved_workspace_is_reused_and_missing_drive_does_not_create_empty_library(self):
        with TemporaryDirectory() as temporary, patch.dict("os.environ", {"REVIEWDESK_DATA_DIR": ""}):
            root = Path(temporary)
            selected = root / "已有库"
            Storage(selected)
            WorkflowState(selected)
            profile = root / "desktop"
            profile.mkdir()
            settings = profile / "desktop.json"
            settings.write_text(json.dumps({"workspace": str(selected)}), encoding="utf-8")
            self.assertTrue(has_workspace(selected))
            self.assertEqual(resolve_workspace(profile), selected.resolve())
            self.assertFalse((profile / "Workspace").exists())
            settings.write_text(json.dumps({"workspace": str(root / "offline-drive")}), encoding="utf-8")
            with self.assertRaises(DesktopError):
                resolve_workspace(profile)
            self.assertFalse((profile / "Workspace").exists())

    def test_explicit_workspace_can_be_used_without_the_folder_dialog(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch("reviewdesk.desktop._choose_workspace") as choose:
                self.assertEqual(resolve_workspace(root / "profile", root / "workspace"), (root / "workspace").resolve())
                choose.assert_not_called()

    def test_successful_switch_commits_pending_only_after_service_starts(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            active = self.workspace(root / "active")
            pending = self.workspace(root / "pending")
            profile = root / "desktop"
            profile.mkdir()
            settings = profile / "desktop.json"
            original = {"workspace": str(active), "pending_workspace": str(pending),
                        "preferences": {"pdf_zoom": 125}, "additional": "keep"}
            settings.write_text(json.dumps(original), encoding="utf-8")
            code, starts = self.launch(profile, expected_config=original)
            self.assertEqual(code, 0)
            self.assertEqual(starts[0][0], pending)
            self.assertTrue(starts[0][1]["workspace_can_switch"])
            self.assertEqual(json.loads(settings.read_text(encoding="utf-8")),
                             {"workspace": str(pending), "preferences": {"pdf_zoom": 125}, "additional": "keep"})

    def test_failure_and_manual_override_keep_a_scheduled_switch(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            active = self.workspace(root / "active")
            pending = self.workspace(root / "pending")
            override = self.workspace(root / "manual")
            profile = root / "desktop"
            profile.mkdir()
            settings = profile / "desktop.json"
            original = {"workspace": str(active), "pending_workspace": str(pending), "preferences": {"pdf_zoom": 125}}
            settings.write_text(json.dumps(original), encoding="utf-8")

            code, _ = self.launch(profile, startup_error=DesktopError("Synthetic startup failure"))
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(settings.read_text(encoding="utf-8")), original)

            code, starts = self.launch(profile, ["--data-dir", override])
            self.assertEqual(code, 0)
            self.assertEqual(starts[0][0], override)
            self.assertEqual(starts[0][1]["profile"], profile.resolve())
            self.assertFalse(starts[0][1]["workspace_can_switch"])
            self.assertEqual(json.loads(settings.read_text(encoding="utf-8")), original)

            code, starts = self.launch(profile, ["--self-test", root / "check.json"])
            self.assertEqual(code, 0)
            self.assertEqual(starts[0][0], active)
            self.assertTrue(starts[0][1]["self_test"])
            self.assertEqual(json.loads(settings.read_text(encoding="utf-8")), original)

    def test_manual_override_without_pending_is_remembered(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            selected = self.workspace(root / "already selected")
            profile = root / "desktop"
            profile.mkdir()
            settings = profile / "desktop.json"
            settings.write_text(json.dumps({"preferences": {"pdf_zoom": 125}}), encoding="utf-8")
            code, _ = self.launch(profile, ["--data-dir", selected])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(settings.read_text(encoding="utf-8")),
                             {"workspace": str(selected), "preferences": {"pdf_zoom": 125}})

    def test_explicit_selection_can_recover_a_missing_pending_workspace(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            previously_active = self.workspace(root / "active")
            selected = self.workspace(root / "selected")
            profile = root / "desktop"
            profile.mkdir()
            settings = profile / "desktop.json"
            original = {"workspace": str(previously_active), "pending_workspace": str(root / "offline")}
            settings.write_text(json.dumps(original), encoding="utf-8")
            code, starts = self.launch(profile)
            self.assertEqual((code, starts), (1, []))
            self.assertEqual(json.loads(settings.read_text(encoding="utf-8")), original)

            with patch("reviewdesk.desktop._choose_workspace", return_value=selected) as choose:
                code, starts = self.launch(profile, ["--choose-workspace"], expected_config=original)
            self.assertEqual(code, 0)
            self.assertEqual(starts[0][0], selected)
            self.assertIn("替换之前安排", choose.call_args.args[1])
            self.assertEqual(json.loads(settings.read_text(encoding="utf-8")), {"workspace": str(selected)})

    def test_native_folder_picker_checks_the_window_origin(self):
        url = "http://127.0.0.1:27501/"
        window = Mock()
        window.get_current_url.return_value = "https://example.invalid/"
        self.assertIsNone(_pick_directory(window, url, 20))
        window.create_file_dialog.assert_not_called()
        window.get_current_url.return_value = url + "#settings"
        window.create_file_dialog.return_value = ("C:/Example/Selected",)
        self.assertEqual(_pick_directory(window, url, 20), "C:/Example/Selected")
        window.create_file_dialog.assert_called_once_with(20, allow_multiple=False)

    def test_native_message_checks_the_source_and_function(self):
        url = "http://127.0.0.1:27501/"
        payload = json.dumps(["pick_workspace_directory", "[]", "request"])
        self.assertTrue(_bridge_message_allowed(url + "#settings", payload, url))
        self.assertFalse(_bridge_message_allowed("http://127.0.0.1:27502/", payload, url))
        self.assertFalse(_bridge_message_allowed("https://example.invalid/", payload, url))
        unrelated = json.dumps(["other_operation", "[]", "request"])
        self.assertFalse(_bridge_message_allowed(url, unrelated, url))
        request = json.dumps(["install_downloaded_update", "[]", "request"])
        self.assertTrue(_bridge_message_allowed(url, request, url))
        self.assertFalse(_bridge_message_allowed("https://example.invalid/", request, url))
        malformed = json.dumps(["install_downloaded_update", '["arbitrary.exe"]', "request"])
        self.assertFalse(_bridge_message_allowed(url, malformed, url))


class DesktopUpdateTest(unittest.TestCase):
    def request_install(self, *, origin=None, confirmed=True, busy=False, changed_file=False,
                        closes=True, duplicate=False):
        url = "http://127.0.0.1:27501/"
        updater = Mock()
        updater.status.return_value = {"state": "ready"}
        updater.prepare_install.return_value = (Path("ReviewDesk-Setup.exe").resolve(), "f" * 64)
        if changed_file:
            updater.prepare_install.side_effect = UpdateError("安装包校验失败。")
        desk = Mock(events={})
        if busy:
            desk.workspace.begin_update_install.side_effect = WorkspaceBusy("审稿任务正在运行。")
        window = Mock()
        window.get_current_url.return_value = origin or url
        window.events.closing = MagicMock()
        window.events.closed = Event()
        if closes:
            window.destroy.side_effect = window.events.closed.set
        webview = Mock(settings={}, FileDialog=Mock(FOLDER=1))
        webview.create_window.return_value = window
        exposed = {}
        window.expose.side_effect = lambda callback: exposed.update({callback.__name__: callback})
        results = []

        def run_window(**options):
            install = exposed["install_downloaded_update"]
            results.append(install())
            if duplicate:
                results.append(install())

        webview.start.side_effect = run_window
        with (
            TemporaryDirectory() as temporary,
            patch.dict("sys.modules", {"webview": webview}),
            patch("reviewdesk.desktop._restrict_web_messages", return_value=nullcontext()),
            patch("reviewdesk.desktop._message", return_value=6 if confirmed else 7) as confirm,
        ):
            plan = _open_window(url, Path(temporary), desk, updater=updater)
        return plan, results, confirm, window, desk, updater

    def test_update_requires_confirmation_and_trusted_window(self):
        for options in ({"origin": "https://example.invalid/"}, {"confirmed": False}):
            with self.subTest(options=options):
                plan, results, confirm, window, desk, updater = self.request_install(**options)
                self.assertIsNone(plan)
                self.assertFalse(results[0]["ok"])
                if "origin" in options:
                    confirm.assert_not_called()
                desk.workspace.begin_update_install.assert_not_called()
                updater.prepare_install.assert_not_called()
                window.destroy.assert_not_called()

    def test_update_returns_handoff_only_after_window_closes(self):
        plan, results, confirm, window, desk, updater = self.request_install(duplicate=True)
        self.assertTrue(results[0]["ok"])
        self.assertFalse(results[1]["ok"])
        self.assertEqual(plan, updater.prepare_install.return_value)
        confirm.assert_called_once()
        updater.prepare_install.assert_called_once()
        window.destroy.assert_called_once()
        desk.workspace.begin_update_install.return_value.assert_not_called()

    def test_update_busy_or_failed_keeps_the_window_usable(self):
        for options in ({"busy": True}, {"changed_file": True}, {"closes": False}):
            with self.subTest(options=options):
                plan, results, _, window, desk, updater = self.request_install(**options)
                self.assertIsNone(plan)
                self.assertFalse(results[0]["ok"])
                if options.get("busy"):
                    updater.prepare_install.assert_not_called()
                else:
                    desk.workspace.begin_update_install.return_value.assert_called_once()
                if options.get("closes", True):
                    window.destroy.assert_not_called()

    def test_helper_uses_trusted_path_waits_and_rechecks_before_opening_setup(self):
        with (
            patch.dict("os.environ", {"SystemRoot": "Z:/untrusted", "DEEPSEEK_API_KEY": "test-key"}),
            patch("reviewdesk.desktop._system_windows_directory", return_value=Path("C:/Windows")),
            patch("reviewdesk.desktop.subprocess.CREATE_NO_WINDOW", 0x08000000, create=True),
            patch("reviewdesk.desktop.subprocess.Popen") as start,
        ):
            _launch_update_after_exit(Path("ReviewDesk-Setup.exe").resolve(), "a" * 64)
        args = start.call_args.args[0]
        kwargs = start.call_args.kwargs
        self.assertEqual(Path(args[0]), Path("C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"))
        self.assertEqual(kwargs["creationflags"], 0x08000000)
        self.assertEqual(kwargs["env"]["SystemRoot"], str(Path("C:/Windows")))
        self.assertNotIn("DEEPSEEK_API_KEY", kwargs["env"])
        self.assertEqual(kwargs["env"]["REVIEWDESK_UPDATE_SHA256"], "a" * 64)
        script = b64decode(args[-1]).decode("utf-16-le")
        self.assertLess(script.index("WaitForExit"), script.index("ComputeHash"))
        self.assertLess(script.index("ComputeHash"), script.index("Process]::Start"))


if __name__ == "__main__":
    unittest.main()
