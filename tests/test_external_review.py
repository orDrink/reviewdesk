"""Isolated API round trips for external reviews. Synthetic documents, no live model."""

import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import pymupdf

from reviewdesk.app import create_app


FIRST = "The coated specimens were held at constant pressure."
SECOND = "Each cell was measured before cycling."
PRIVATE = "Private concern for the handling editor."


class ExternalReviewTest(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        app = create_app(folder, start_mail=False)
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1"))
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((52, 80), FIRST)
            pdf.new_page().insert_text((52, 92), SECOND)
            self.pdf = pdf.tobytes()
        response = self.client.post("/api/manuscripts", files={"files": ("fixture.pdf", self.pdf, "application/pdf")},
                                    data={"metadata": json.dumps({"title": "Synthetic paper title"})})
        self.assertEqual(response.status_code, 201, response.text)
        paper = response.json()
        self.file = paper["files"][0]["id"]
        self.paper = "/api/manuscripts/" + paper["id"]
        self.save = self.paper + "/external-review"
        self.preview = self.save + "/preview"
        self.report = {
            "summary_en": "Check the procedure.",
            "overview": [{"title": "研究设计与证据", "en": "Clarify the baseline.", "pages": [2, 8]}],
            "recommendation": "major_revision", "decision_reason_en": PRIVATE,
            "issues": [
                {"page": 1, "quote": FIRST, "comment_en": "What was the pressure?", "severity": "major",
                 "request_en": "Give the value."},
                {"page": 2, "quote": SECOND, "comment_en": "When was it measured?", "severity": "minor"},
            ],
        }

    def save_report(self, report, linked=True):
        response = self.client.post(self.save, json={"report": report, "file_id": self.file if linked else None,
                                                    "source_label": "External tool"})
        self.assertEqual(response.status_code, 201, response.text)
        result = response.json()
        self.assertEqual(result["kind"], "review")
        self.assertTrue(result["data"]["external_review"])
        return "/api/artifacts/" + result["id"]

    def highlights(self, path):
        pdf = self.client.get(path + "/annotated.pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        with pymupdf.open(stream=pdf.content, filetype="pdf") as doc:
            return [(page.number + 1, mark.type[1], mark.info["content"]) for page in doc for mark in page.annots()]

    def test_preview_is_local_read_only_and_confirmation_rechecks_all_evidence(self):
        original = self.client.get(self.paper).json()
        with patch("reviewdesk.external_review.workflow.ChatClient") as model:
            body = {"text": json.dumps(self.report), "file_id": self.file}
            preview = self.client.post(self.preview, json=body)
            self.assertEqual(preview.status_code, 200, preview.text)
            report = preview.json()["report"]
            self.assertEqual(report["overview"][0]["pages"], [2])
            self.assertTrue(report["warnings"])
            self.assertTrue(all(row["rects"] and row["verified"] for row in report["issues"]))
            valid = report["issues"][0]["rects"]
            forged = [[0, 0, 1, 1]]
            report["issues"][0].update(rects=forged, decision="rejected", source="manual")
            report["issues"][1].update(quote="This text is not in the paper.", verified=True, rects=forged,
                                       manual_check="", pdf_located=True)
            report.update(markdown="Forged body", selected_keys=["ai:1"], decisions={"ai:1": "accepted"})
            fresh = self.client.post(self.preview, json={"file_id": self.file, "report": report})
            self.assertFalse(fresh.json()["report"]["issues"][1]["verified"])
            self.assertEqual(original, self.client.get(self.paper).json())
            artifact = self.save_report(report)
            model.assert_not_called()
        view = self.client.get(artifact + "/candidates?reader=true").json()
        self.assertEqual(view["selected"], ["ai:0"])
        self.assertEqual(view["issues"][0]["rects"], valid)
        self.assertEqual(view["excluded"][0]["rects"], [])
        self.assertFalse(view["excluded"][0]["verified"])
        self.assertNotIn("Forged body", self.client.get(artifact + "/download").text)
        self.assertEqual(len(self.highlights(artifact)), 1)
        vote = {"key": "ai:1", "decision": "accepted"}
        self.assertEqual(self.client.post(artifact + "/vote", json=vote).status_code, 400)
        self.assertEqual(self.client.post(artifact + "/vote", json={**vote, "confirmed": True}).status_code, 200)
        self.assertEqual(len(self.highlights(artifact)), 1)

    def test_rejections_and_highlights_stay_with_their_own_pdf_version(self):
        first = self.save_report(self.report)
        second = self.save_report(self.report)
        self.assertNotEqual(first, second)
        self.assertEqual(len(self.client.get(self.paper).json()["artifacts"]), 2)
        self.assertEqual(self.client.get(self.paper).json()["annotations"], [])
        expected = self.highlights(second)
        self.assertEqual([(n, k) for n, k, _ in expected], [(1, "Highlight"), (2, "Highlight")])
        self.assertIn("Give the value.", expected[0][2])
        self.assertNotIn(PRIVATE, str(expected))
        for n in (0, 1):
            vote = self.client.post(first + "/vote", json={"key": f"ai:{n}", "decision": "rejected"})
            self.assertEqual(vote.status_code, 200)
            if not n:
                self.assertEqual(self.highlights(first), expected[1:])
        self.assertEqual(self.client.get(first + "/annotated.pdf").status_code, 400)
        self.assertEqual(self.highlights(second), expected)
        self.assertEqual(self.client.get("/api/files/" + self.file + "/original").content, self.pdf)

    def test_author_export_omits_editor_reason_and_recommendation(self):
        path = self.save_report(self.report)
        public = self.client.get(path + "/download?format=md").text
        private = self.client.get(path + "/download?format=md&include_editor=true").text
        for expected in ("Check the procedure.", "Clarify the baseline.", "What was the pressure?", "Give the value."):
            self.assertIn(expected, public)
        for sensitive in (PRIVATE, "Major revision"):
            self.assertNotIn(sensitive, public)
            self.assertIn(sensitive, private)

    def test_unlinked_report_preserves_text_without_highlights_and_rejects_another_papers_file(self):
        another = self.client.post("/api/manuscripts", data={"metadata": json.dumps({"title": "Another"})}).json()
        self.save = "/api/manuscripts/" + another["id"] + "/external-review"
        body = {"file_id": self.file, "report": self.report}
        for url in (self.save, self.save + "/preview"):
            self.assertEqual(self.client.post(url, json=body).status_code, 400)
        path = self.save_report(self.report, linked=False)
        data = self.client.get(path).json()["data"]
        self.assertIn("What was the pressure?", data["markdown"])
        self.assertTrue(all(not row["verified"] and not row["rects"] for row in data["issues"]))
        self.assertEqual(self.client.get(path + "/annotated.pdf").status_code, 400)
        self.assertEqual(self.client.get(self.paper).json()["artifacts"], [])

    def test_remote_recognition_requires_target_and_permission_and_sends_only_pasted_report(self):
        prompt = self.client.get("/api/external-review/prompt?genre=systematic&language=en").json()["prompt"]
        self.assertIn("Meta", prompt)
        self.assertNotIn("Synthetic paper title", prompt)
        target = self.client.get("/api/settings").json()["selection_target"]
        text = f'Page 1: "{FIRST}" What was the pressure?'
        req = {"use_ai": True, "text": text, "file_id": self.file}
        with patch("reviewdesk.external_review.workflow.ChatClient") as model:
            for options, error in (({}, 409), ({"target": target}, 403),
                                   ({"target": "0" * 64, "allow_ai": True, "allow_remote": True}, 409),
                                   ({"target": target, "allow_ai": True}, 403)):
                self.assertEqual(self.client.post(self.preview, json={**req, **options}).status_code, error)
            model.assert_not_called()
            model.return_value.complete.return_value = {"issues": [{"page": 1, "quote": FIRST,
                                                                     "comment_en": "What was the pressure?"}]}
            req.update(target=target, allow_ai=True, allow_remote=True)
            reply = self.client.post(self.preview, json=req)
            self.assertEqual(reply.status_code, 200, reply.text)
            self.assertTrue(reply.json()["report"]["issues"][0]["verified"])
            model.return_value.complete.assert_called_once()
            payload = model.return_value.complete.call_args.args[0]
            self.assertEqual(payload["pasted_report"], text)
            for hidden in (SECOND, "Synthetic paper title", self.file):
                self.assertNotIn(hidden, str(payload))
        self.assertEqual(self.client.get(self.paper).json()["artifacts"], [])
