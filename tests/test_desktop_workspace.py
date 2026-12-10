"""Check that desktop startup reuses the chosen data directory."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from reviewdesk.desktop import DesktopError, has_workspace, resolve_workspace
from reviewdesk.state import WorkflowState
from reviewdesk.storage import Storage


class DesktopWorkspaceTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
