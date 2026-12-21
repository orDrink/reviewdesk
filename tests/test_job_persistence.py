"""Verify the reported coverage and retain consistent local results on failure."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from fastapi.testclient import TestClient
import pymupdf

from reviewdesk.app import create_app


def wait_for_job(client, identifier):
    deadline = monotonic() + 4
    while monotonic() < deadline:
        job = client.get("/api/jobs/" + identifier).json()
        if job["state"] not in {"queued", "running"}:
            return job
        sleep(0.02)
    raise AssertionError("The synthetic review job did not finish")


class JobPersistenceTest(unittest.TestCase):
    def prepare(self, client):
        settings = client.put("/api/settings", json={"provider": "ollama", "model": "fixture"})
        self.assertTrue(settings.is_success, settings.text)
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), "A synthetic piece of page evidence.")
            pdf.new_page().insert_text((72, 72), "Other page.")
            uploaded = client.post("/api/manuscripts", files={"files": ("fixture.pdf", pdf.tobytes(), "application/pdf")})
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        record = uploaded.json()
        return "/api/manuscripts/" + record["id"], record["files"][0]["id"]

    def start(self, client, path, file_id):
        response = client.post(path + "/jobs", json={"file_id": file_id, "mode": "review", "allow_ai": True})
        self.assertEqual(response.status_code, 202, response.text)
        return wait_for_job(client, response.json()["id"])

    def test_coverage_denominator_counts_physical_pages(self):
        with TemporaryDirectory() as directory, TestClient(create_app(Path(directory)), base_url="http://127.0.0.1") as client:
            path, file_id = self.prepare(client)
            simulated = {"review": {"language": "English", "markdown": "# Synthetic review"},
                         "coverage": {"reviewed_pages": 1, "total_pages": 1}}
            with (patch("reviewdesk.pdf_reading.MAX_PDF_PAGES", 1),
                  patch("reviewdesk.workflow.run_workflow", return_value=simulated)):
                job = self.start(client, path, file_id)
            self.assertEqual(job["state"], "completed")
            self.assertIn("人工核读", job["message"])
            record = client.get(path).json()
            artifact = client.get("/api/artifacts/" + record["artifacts"][0]["id"]).json()
            self.assertEqual(artifact["data"]["coverage"], {
                "reviewed_pages": 1, "total_pages": 2, "unindexed_pages": 1, "pdf_located_issues": 0,
                "pdf_partial_locations": 0,
            })

    def test_deepseek_env_key_can_pass_connection_test_and_recover_from_review_522(self):
        with TemporaryDirectory() as directory, TestClient(create_app(directory, start_mail=False),
                                                           base_url="http://127.0.0.1") as client:
            path, file_id = self.prepare(client)
            env_name = "REVIEWDESK_TEST_DEEPSEEK_KEY"
            replies = {"test": {"ok": True}, "review_block": {"synopsis": "Synthetic evidence.", "issues": []},
                       "synthesize_review": {"summary_zh": "合成摘要。", "summary_en": "Synthetic summary.",
                                             "recommendation": "minor_revision", "recommended_indices": []}}
            calls = []

            def transport(model_client, request, **_kwargs):
                self.assertEqual(model_client.headers["Authorization"], "Bearer fixture-token")
                task = json.loads(request["messages"][1]["content"])["task"]
                calls.append(task)
                if task == "synthesize_review" and calls.count(task) == 1:
                    raise HTTPError(model_client.url, 522, "Synthetic upstream timeout", {}, None)
                return json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(replies[task])}}]}).encode()

            with (patch.dict("os.environ", {env_name: "fixture-token"}),
                  patch("reviewdesk.workflow.ChatClient._post", autospec=True, side_effect=transport),
                  patch("reviewdesk.workflow.ChatClient._wait_before_retry")):
                saved = client.put("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com",
                                                           "model": "deepseek-flash", "api_key_env": env_name})
                self.assertTrue(saved.is_success, saved.text)
                self.assertTrue(client.post("/api/settings/test", json={"allow_remote": True}).json()["ok"])
                created = client.post(path + "/jobs", json={"file_id": file_id, "mode": "review",
                                                             "allow_ai": True, "allow_remote": True})
                self.assertEqual(created.status_code, 202, created.text)
                job = wait_for_job(client, created.json()["id"])
            self.assertEqual(job["state"], "completed", job)
            self.assertEqual(calls, ["test", "review_block", "synthesize_review", "synthesize_review"])
            artifacts = client.get(path).json()["artifacts"]
            self.assertEqual(len(artifacts), 1)

    def test_review_reextracts_the_original_when_legacy_index_is_partial(self):
        with TemporaryDirectory() as directory, TestClient(create_app(Path(directory)), base_url="http://127.0.0.1") as client:
            path, file_id = self.prepare(client)
            with client.app.state.desk.library._connect(write=True) as connection:
                connection.execute("DELETE FROM pages WHERE file_id = ? AND page = 2", (file_id,))
            self.assertIn("Other page", client.get(f"/api/files/{file_id}/pages/2/text").json()["text"])
            simulated = {"review": {"language": "English", "markdown": "# Synthetic review"}}
            with patch("reviewdesk.workflow.run_workflow", return_value=simulated) as run:
                job = self.start(client, path, file_id)
            self.assertEqual(job["state"], "completed")
            self.assertIn("Other page", run.call_args.kwargs["pages"][1]["text"])

    def test_failed_finalization_only_reverts_new_automatic_marks(self):
        with TemporaryDirectory() as directory, TestClient(create_app(Path(directory)), base_url="http://127.0.0.1") as client:
            path, file_id = self.prepare(client)
            checked = client.post(path + "/annotations", json={
                "file_id": file_id, "page": 1, "comment": "Existing manual comment",
            })
            self.assertEqual(checked.status_code, 201, checked.text)
            simulated = {"review": {"language": "English", "markdown": "# Synthetic review"},
                         "issues": [{"page": 1, "verified": True, "recommended": True,
                                     "quote": "A synthetic piece", "comment": "New test mark", "severity": "major"}]}
            with (patch("reviewdesk.workflow.run_workflow", return_value=simulated),
                  patch.object(client.app.state.desk.state, "finish_job", side_effect=OSError)):
                job = self.start(client, path, file_id)
            self.assertEqual(job["state"], "failed")
            record = client.get(path).json()
            self.assertEqual([item["id"] for item in record["annotations"]], [checked.json()["id"]])
            self.assertEqual(record["artifacts"], [])


if __name__ == "__main__":
    unittest.main()
