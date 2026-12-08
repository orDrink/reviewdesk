"""Exercise final review adoption using local, synthetic manuscripts."""

from datetime import datetime
import json
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from reviewdesk.app import create_app


REVIEW_TEXT = (
    "# Adopted comments\n\n"
    "Please clarify the synthetic analysis.\n\n"
    "## Confidential comments to the editor\n\n"
    "Private synthetic note.\n\n"
    "## Additional remarks\n\n"
    "Please report the comparison.\n"
)


class ReviewCompletionTest(unittest.TestCase):
    def create_manuscript(self, client, title="Synthetic review completion"):
        response = client.post("/api/manuscripts", data={
            "metadata": json.dumps({"title": title, "status": "reviewing", "due_date": "2034-04-15"}),
        })
        self.assertTrue(response.is_success, response.text)
        return "/api/manuscripts/" + response.json()["id"]

    def create_draft(self, client, manuscript_path):
        response = client.post(manuscript_path + "/report", json={"template": "journal", "language": "English"})
        self.assertTrue(response.is_success, response.text)
        return "/api/artifacts/" + response.json()["id"]

    def complete(self, client, manuscript_path, **fields):
        response = client.post(manuscript_path + "/complete-review", json=fields)
        self.assertTrue(response.is_success, response.text)
        return response.json()

    def test_adopted_markdown_survives_source_edits_and_restart(self):
        with TemporaryDirectory() as directory:
            with TestClient(create_app(directory), base_url="http://127.0.0.1") as client:
                manuscript = self.create_manuscript(client)
                draft = self.create_draft(client, manuscript)
                composed = client.post(draft + "/compose", json={
                    "display_language": "en", "summary_en": "Synthetic comparison", "recommendation": "major_revision",
                })
                self.assertTrue(composed.is_success, composed.text)
                source_id = composed.json()["id"]
                source_path = "/api/artifacts/" + source_id
                source_markdown = composed.json()["data"]["markdown"]
                self.assertIn("Synthetic review completion", client.get("/api/calendar.ics").text)

                completed = self.complete(client, manuscript, artifact_id=source_id, markdown=REVIEW_TEXT)
                snapshot = completed["final_review"]
                final_path = "/api/artifacts/" + snapshot["artifact_id"]
                self.assertEqual(completed["status"], "submitted")
                self.assertEqual(snapshot["source_artifact_id"], source_id)
                self.assertEqual(snapshot["recommendation"], "major_revision")
                self.assertIsNotNone(datetime.fromisoformat(snapshot["completed_at"]).tzinfo)
                self.assertNotIn("Synthetic review completion", client.get("/api/calendar.ics").text)
                self.assertEqual(client.get(source_path).json()["data"]["markdown"], source_markdown)

                changed = client.patch(source_path, json={"markdown": "# Continued draft edits"})
                self.assertTrue(changed.is_success, changed.text)
                self.assertEqual(changed.json()["data"]["markdown"], "# Continued draft edits")
                self.assertTrue(client.patch(final_path, json={"markdown": "Overwrite"}).is_client_error)

            with TestClient(create_app(directory), base_url="http://127.0.0.1") as client:
                persisted = client.get(manuscript).json()
                self.assertEqual(persisted["status"], "submitted")
                self.assertEqual(persisted["final_review"]["artifact_id"], snapshot["artifact_id"])
                final = client.get(final_path).json()
                self.assertEqual(final["kind"], "final_review")
                self.assertEqual(final["data"]["markdown"], REVIEW_TEXT)

                author = client.get(final_path + "/download?format=md")
                editor = client.get(final_path + "/download?format=md&include_editor=true")
                self.assertTrue(author.is_success, author.text)
                self.assertIn("Please clarify the synthetic analysis.", author.text)
                self.assertIn("Please report the comparison.", author.text)
                self.assertNotIn("Private synthetic note.", author.text)
                self.assertEqual(editor.text, REVIEW_TEXT)

    def test_completion_is_idempotent_and_replacement_preserves_history(self):
        with TemporaryDirectory() as directory, TestClient(create_app(directory), base_url="http://127.0.0.1") as client:
            manuscript = self.create_manuscript(client)
            first_text = "# First adopted opinion\n"
            first = self.complete(client, manuscript, markdown=first_text)
            first_id = first["final_review"]["artifact_id"]
            retry = self.complete(client, manuscript, markdown=first_text)
            self.assertEqual([item["artifact_id"] for item in retry["final_review_history"]], [first_id])
            self.assertEqual(retry["final_review"]["completed_at"], first["final_review"]["completed_at"])

            second_text = "# Second adopted opinion\n"
            draft = self.create_draft(client, manuscript)
            self.assertTrue(client.patch(draft, json={"markdown": second_text}).is_success)
            source_id = draft.rsplit("/", 1)[-1]
            missing_previous = client.post(manuscript + "/complete-review", json={"artifact_id": source_id})
            self.assertEqual(missing_previous.status_code, 409)
            replaced = self.complete(client, manuscript, artifact_id=source_id, previous_final_artifact_id=first_id)
            second_id = replaced["final_review"]["artifact_id"]
            self.assertNotEqual(first_id, second_id)
            self.assertEqual([item["artifact_id"] for item in replaced["final_review_history"]], [second_id, first_id])
            stale = client.post(manuscript + "/complete-review", json={
                "markdown": "# Stale confirmation", "previous_final_artifact_id": first_id,
            })
            self.assertEqual(stale.status_code, 409)
            self.assertEqual(client.get(manuscript).json()["final_review"]["artifact_id"], second_id)
            self.assertEqual(client.get("/api/artifacts/" + first_id).json()["data"]["markdown"], first_text)
            self.assertEqual(client.get("/api/artifacts/" + second_id).json()["data"]["markdown"], second_text)

    def test_invalid_artifacts_and_empty_manual_review_do_not_complete(self):
        with TemporaryDirectory() as directory, TestClient(create_app(directory), base_url="http://127.0.0.1") as client:
            target = self.create_manuscript(client, "Synthetic target")
            other = self.create_manuscript(client, "Synthetic other manuscript")
            other_draft = self.create_draft(client, other).rsplit("/", 1)[-1]
            translation = client.app.state.desk.state.add_artifact(
                target.rsplit("/", 1)[-1], None, "translation", "English", {"pages": []},
            )
            for data in ({"artifact_id": other_draft}, {"artifact_id": translation["id"]}, {"markdown": "   "}):
                response = client.post(target + "/complete-review", json=data)
                self.assertTrue(response.is_client_error, response.text)
            record = client.get(target).json()
            self.assertEqual(record["status"], "reviewing")
            self.assertIsNone(record["final_review"])
            self.assertEqual(record["final_review_history"], [])


if __name__ == "__main__":
    unittest.main()
