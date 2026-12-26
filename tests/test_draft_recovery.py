"""Recovery copies and concurrent editing use isolated synthetic workspaces."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from reviewdesk.app import create_app
from reviewdesk.backup import create_backup, restore_backup


class DraftRecoveryTest(unittest.TestCase):
    first = "a" * 32
    second = "b" * 32

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "source"
        self.client = self.enterContext(TestClient(create_app(self.path), base_url="http://127.0.0.1"))
        self.state = self.client.app.state.desk.state
        response = self.client.post("/api/manuscripts", data={"metadata": json.dumps({"title": "Synthetic paper"})})
        self.assertTrue(response.is_success, response.text)
        self.paper = response.json()["id"]
        self.manuscript = "/api/manuscripts/" + self.paper
        self.draft = self.state.add_artifact(self.paper, None, "review", "English", {"markdown": "Original"})
        self.url = "/api/artifacts/" + self.draft["id"]

    def checkpoint(self, text, session=None):
        response = self.client.put(self.url + "/recovery", json={"session_id": session or self.first, "markdown": text})
        self.assertTrue(response.is_success, response.text)
        return response.json()["token"]

    def test_legacy_report_supports_editing_and_recovery_without_candidates(self):
        old = self.state.add_artifact(self.paper, None, "report", "English", {"markdown": "Old version"})
        self.url = "/api/artifacts/" + old["id"]
        token = self.checkpoint("Unfinished")
        summary = self.client.get("/api/manuscripts").json()[0]
        self.assertEqual(summary["recovery_count"], 1)
        self.assertNotIn("Unfinished", json.dumps(summary))
        self.assertEqual(self.client.get(self.url + "/recovery/" + token).json()["markdown"], "Unfinished")
        saved = self.client.patch(self.url, json={"markdown": "New version", "expected_markdown": "Old version",
                                                  "recovery_session": self.first})
        self.assertEqual(saved.json()["data"]["markdown"], "New version")
        self.assertEqual(self.client.get("/api/manuscripts").json()[0]["recovery_count"], 0)

    def test_two_editors_cannot_silently_overwrite_or_clear_each_other(self):
        self.checkpoint("Draft A")
        second_token = self.checkpoint("Draft B", self.second)
        details = self.client.get(self.manuscript).json()
        self.assertEqual(len(details["artifacts"][0]["recoveries"]), 2)
        self.assertNotIn("Draft B", json.dumps(details))
        self.assertEqual(self.client.get(self.url + "/download?format=md&include_editor=true").text, "Original")
        self.state.update_review_fields(self.draft["id"], {"decisions": {"ai:1": "accepted"}})
        first = self.client.patch(self.url, json={
            "markdown": "Draft A", "expected_markdown": "Original", "recovery_session": self.first,
        })
        self.assertTrue(first.is_success, first.text)
        self.assertEqual(first.json()["data"]["decisions"], {"ai:1": "accepted"})
        second_body = {"markdown": "Draft B", "expected_markdown": "Original", "recovery_session": self.second}
        self.assertEqual(self.client.patch(self.url, json=second_body).status_code, 409)
        remaining = self.client.get(self.manuscript).json()["artifacts"][0]["recoveries"]
        self.assertEqual([r["token"] for r in remaining], [second_token])
        fork = self.client.patch(self.url, json={**second_body, "as_copy": True})
        self.assertTrue(fork.is_success, fork.text)
        self.assertEqual(fork.json()["data"]["markdown"], "Draft B")
        self.assertNotEqual(fork.json()["id"], self.draft["id"])
        self.assertEqual(self.client.get(self.url).json()["data"]["markdown"], "Draft A")
        self.assertFalse(any(a.get("recoveries") for a in self.state.artifacts(self.paper)))

    def test_backup_and_restore_preserve_unfinished_text_separately(self):
        token = self.checkpoint("Unfinished text")
        archive = self.root / "test.zip"
        create_backup(self.path, archive)
        target = self.root / "restored"
        restore_backup(archive, target)
        with TestClient(create_app(target), base_url="http://127.0.0.1") as restored:
            recovery_url = self.url + "/recovery/" + token
            preview = restored.get(recovery_url)
            self.assertEqual(preview.json(), {"markdown": "Unfinished text", "saved_markdown": "Original"})
            payload = {"as_copy": True, "recovery_token": token, "markdown": "Unfinished text"}
            self.assertTrue(restored.patch(self.url, json=payload).is_success)
            self.assertEqual(restored.patch(self.url, json=payload).status_code, 409)
            self.assertEqual(restored.get(self.url).json()["data"]["markdown"], "Original")
            artifacts = restored.get(self.manuscript).json()["artifacts"]
            self.assertEqual(len(artifacts), 2)
            self.assertFalse(any(a.get("recoveries") for a in artifacts))

    def test_stale_recovery_tokens_do_not_remove_newer_text(self):
        old = self.checkpoint("old")
        new = self.checkpoint("new")
        self.assertEqual(self.client.delete(self.url + "/recovery/" + old).status_code, 409)
        wrong = self.client.patch(self.url, json={"as_copy": True, "recovery_token": old, "markdown": "old"})
        self.assertEqual(wrong.status_code, 409)
        self.assertEqual(len(self.state.artifacts(self.paper)), 1)
        self.assertEqual(self.client.delete(self.url + "/recovery/" + new).status_code, 204)
        self.checkpoint("Temporary text")
        self.assertFalse(self.checkpoint(None))
        self.assertNotIn("recoveries", self.state.artifacts(self.paper)[0])
        translation = self.state.add_artifact(self.paper, None, "translation", "English", {})
        response = self.client.put("/api/artifacts/" + translation["id"] + "/recovery",
                                   json={"session_id": self.first, "markdown": "Bad source"})
        self.assertEqual(response.status_code, 400)
