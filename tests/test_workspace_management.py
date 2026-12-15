"""Exercise desktop workspace management with disposable, synthetic data."""

from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from zipfile import ZipFile

from fastapi.testclient import TestClient

from reviewdesk import __version__
from reviewdesk.app import create_app
from reviewdesk.state import WorkflowState
from reviewdesk.storage import Storage
from reviewdesk.workspace import WorkspaceBusy


class WorkspaceManagementTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.data = self.root / "工作区"
        self.profile = self.root / "desktop"
        self.profile.mkdir()
        self.profile_file = self.profile / "desktop.json"
        self.profile_file.write_text(json.dumps({"workspace": str(self.data)}), encoding="utf-8")

    def client(self, *, desktop=True):
        app = create_app(self.data, start_mail=False, workspace_profile=self.profile if desktop else None)
        return TestClient(app, base_url="http://127.0.0.1")

    def body(self, response):
        self.assertTrue(response.is_success, response.text)
        return response.json()

    def location(self, client, action, target):
        return client.post("/api/workspace/location", json={"action": action, "path": str(target)})

    def test_export_and_import_round_trip_preserves_records_and_keeps_secrets_out(self):
        content = b"Synthetic-only workspace attachment"
        target = self.root / "恢复的审稿库"
        target.mkdir()
        with self.client() as client:
            manuscript = self.body(client.post("/api/manuscripts", data={"metadata": '{"title":"Synthetic review"}'},
                                               files={"files": ("notes.txt", content, "text/plain")}))
            manuscript_path = f"/api/manuscripts/{manuscript['id']}"
            final = self.body(client.post(f"{manuscript_path}/complete-review", json={"markdown": "# Synthetic review"}))
            self.body(client.put("/api/settings", json={"api_key": "dummy-secret-stays-in-memory"}))
            secret_file = self.data / ".env"
            secret_file.write_text("API_KEY=unrelated-file-does-not-export", encoding="utf-8")

            status = self.body(client.get("/api/workspace"))
            self.assertEqual(status["version"], __version__)
            self.assertEqual(status["data_dir"], str(self.data.resolve()))
            self.assertTrue(status["can_switch"])
            self.assertEqual(status["counts"], {"manuscripts": 1, "files": 1, "final_reviews": 1, "active_jobs": 0})

            backup = client.get("/api/workspace/export")
            self.assertTrue(backup.is_success, backup.text if not backup.is_success else "")
            self.assertIn("attachment", backup.headers["content-disposition"])
            with ZipFile(BytesIO(backup.content)) as archive:
                self.assertEqual(set(archive.namelist()), {
                    "library.sqlite3", "workflow.sqlite3", "reviewdesk-backup.json",
                    f"originals/{manuscript['files'][0]['id']}",
                })
                self.assertNotIn(b"dummy-secret-stays-in-memory", archive.read("workflow.sqlite3"))

            restored = self.body(client.post("/api/workspace/import", data={"path": str(target)},
                                             files={"file": ("reviewdesk.zip", backup.content, "application/zip")}))
            self.assertEqual(restored["pending_data_dir"], str(target.resolve()))
            self.assertEqual(restored["data_dir"], str(self.data.resolve()))
            self.assertEqual(json.loads(self.profile_file.read_text(encoding="utf-8"))["workspace"], str(self.data))
            data = Storage(target)
            paper = data.get_manuscript(manuscript["id"])
            self.assertEqual(data.file_path(paper["files"][0]).read_bytes(), content)
            self.assertEqual(paper["final_review"]["artifact_id"], final["final_review"]["artifact_id"])
            self.assertTrue(secret_file.is_file())
            self.assertFalse((target / ".env").exists())

    def test_copy_open_create_and_cancel_never_replace_a_library(self):
        with self.client() as client:
            paper = client.post("/api/manuscripts", data={"metadata": '{"title":"Copy test"}'})
            manuscript_id = self.body(paper)["id"]
            copy = self.root / "Copied library"
            result = self.body(self.location(client, "copy", copy))
            self.assertEqual(result["pending_data_dir"], str(copy.resolve()))
            self.assertEqual(Storage(copy).get_manuscript(manuscript_id)["title"], "Copy test")

            cancelled = self.body(client.post("/api/workspace/cancel", json={}))
            self.assertFalse(cancelled["pending_data_dir"])
            self.assertTrue((copy / "library.sqlite3").is_file())
            self.assertTrue(self.location(client, "copy", copy).is_client_error)
            self.assertEqual(self.body(self.location(client, "open", copy))["pending_data_dir"], str(copy.resolve()))

            empty = self.root / "New workspace"
            self.assertEqual(self.body(self.location(client, "create", empty))["pending_data_dir"], str(empty.resolve()))
            self.assertEqual(Storage(empty).list_manuscripts(), [])
            self.assertTrue(self.location(client, "create", self.data).is_client_error)
            self.assertEqual(self.body(client.get("/api/manuscripts"))[0]["id"], manuscript_id)

    def test_invalid_archive_cross_origin_and_browser_switch_are_rejected(self):
        with self.client() as client:
            destination = self.root / "Invalid backup"
            invalid = client.post("/api/workspace/import", data={"path": str(destination)},
                                  files={"file": ("fail.zip", b"invalid ZIP", "application/zip")})
            self.assertTrue(invalid.is_client_error)
            self.assertFalse(destination.exists())
            cross_origin = client.post("/api/workspace/location", json={"action": "create", "path": str(destination)},
                                      headers={"Origin": "http://example.invalid"})
            self.assertEqual(cross_origin.status_code, 403)
            self.assertFalse(destination.exists())

        with self.client(desktop=False) as client:
            status = self.body(client.get("/api/workspace"))
            self.assertEqual(status["mode"], "browser")
            self.assertFalse(status["can_switch"])
            self.assertTrue(self.location(client, "create", destination).is_client_error)
            self.assertTrue(client.get("/api/workspace/export").is_success)
            self.assertFalse(destination.exists())

    def test_snapshot_waits_for_workflow_or_mail_to_be_idle(self):
        client = self.client()
        with client:
            desk = client.app.state.desk
            job = desk.state.create_job("synthetic-paper", "synthetic-file", "review", "test")
            self.assertEqual(client.get("/api/workspace/export").status_code, 409)
            target = self.root / "Copy while busy"
            self.assertEqual(self.location(client, "copy", target).status_code, 409)
            self.assertFalse(target.exists())
            desk.state.update_job(job["id"], "cancelled", 0, "Synthetic job cancelled")

            desk.mail.running = True
            self.assertEqual(client.get("/api/workspace/export").status_code, 409)
            desk.mail.running = False
            self.assertTrue(client.get("/api/workspace/export").is_success)

    def test_preferences_persist_after_restart_and_are_separate_from_the_library(self):
        desired = {"landing": "deadlines", "pdf_zoom": 140, "show_status_bar": False,
                   "theme": "plum", "appearance": "dark", "check_updates_on_start": False,
                   "download_updates_automatically": False}
        with self.client() as client:
            self.assertEqual(self.body(client.get("/api/preferences")),
                             {"landing": "overview", "pdf_zoom": 100, "show_status_bar": True,
                              "theme": "navy", "appearance": "system", "check_updates_on_start": True,
                              "download_updates_automatically": True})
            self.assertEqual(self.body(client.put("/api/preferences", json=desired)), desired)
            self.assertTrue(client.put("/api/preferences", json={**desired, "pdf_zoom": 900}).is_client_error)
            self.assertTrue(client.put("/api/preferences", json={"theme": "unavailable"}).is_client_error)

        other = self.root / "Another workspace"
        Storage(other)
        WorkflowState(other)
        with TestClient(create_app(other, start_mail=False, workspace_profile=self.profile),
                        base_url="http://127.0.0.1") as client:
            self.assertEqual(self.body(client.get("/api/preferences")), desired)

    def test_update_routes_use_the_installation_service_and_saved_preferences(self):
        with self.client(desktop=False) as client:
            self.assertFalse(self.body(client.get("/api/updates"))["enabled"])
            self.assertEqual(client.post("/api/updates/check").status_code, 403)
            self.assertEqual(client.post("/api/updates/download").status_code, 403)

        service = Mock()
        service.status.return_value = {"enabled": True, "state": "idle"}
        service.start_check.return_value = {"enabled": True, "state": "checking"}
        service.start_download.return_value = {"enabled": True, "state": "downloading"}
        with TestClient(create_app(self.data, start_mail=False, workspace_profile=self.profile, updater=service),
                        base_url="http://127.0.0.1") as client:
            service.start_check.assert_called_once_with(auto_download=True)
            self.assertEqual(self.body(client.get("/api/updates"))["state"], "idle")
            self.assertEqual(client.put("/api/preferences", json={"check_updates_on_start": False,
                                                                     "download_updates_automatically": False}).status_code, 200)
            self.assertEqual(client.post("/api/updates/check", headers={"Origin": "https://example.invalid"}).status_code, 403)
            self.assertEqual(self.body(client.post("/api/updates/check"))["state"], "checking")
            service.start_check.assert_called_with(auto_download=False)
            self.assertEqual(self.body(client.post("/api/updates/download"))["state"], "downloading")
        service.close.assert_called_once()

        service.reset_mock()
        with TestClient(create_app(self.data, start_mail=False, workspace_profile=self.profile, updater=service),
                        base_url="http://127.0.0.1"):
            service.start_check.assert_not_called()

    def test_install_handoff_waits_for_work_and_prevents_new_writes(self):
        client = self.client()
        with client:
            desk = client.app.state.desk
            desk.mail.running = True
            with self.assertRaises(WorkspaceBusy):
                desk.workspace.begin_update_install()
            desk.mail.running = False
            resume = desk.workspace.begin_update_install()
            self.assertTrue(desk.mail.paused)
            self.assertEqual(client.post("/api/manuscripts", data={"metadata": '{"title":"Blocked"}'}).status_code, 409)
            self.assertEqual(client.get("/api/workspace/export").status_code, 409)
            self.assertEqual(self.location(client, "create", self.root / "Blocked library").status_code, 409)
            resume()
            self.assertFalse(desk.mail.paused)
            self.assertEqual(client.post("/api/manuscripts", data={"metadata": '{"title":"Allowed"}'}).status_code, 201)


if __name__ == "__main__":
    unittest.main()
