"""Check that desktop startup reuses the chosen data directory."""

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from reviewdesk.desktop import (
    DesktopError, _bridge_message_allowed, _pick_directory, has_workspace, main, resolve_workspace,
)
from reviewdesk.state import WorkflowState
from reviewdesk.storage import Storage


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
            patch("reviewdesk.desktop._open_window"),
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


if __name__ == "__main__":
    unittest.main()
