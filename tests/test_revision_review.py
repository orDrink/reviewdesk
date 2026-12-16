"""Synthetic PDF layout and grounded revision evidence regressions."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from reviewdesk import pdf_reading, revision_review, workflow
from reviewdesk.app import create_app


class ReadingOrderTest(unittest.TestCase):
    def test_two_column_page_keeps_both_columns_and_scanned_page(self):
        with TemporaryDirectory() as directory, pymupdf.open() as document:
            path = Path(directory) / "columns.pdf"
            page = document.new_page(width=610, height=790)
            page.insert_text((90, 75), "Synthetic two-column title across the center of the page", fontsize=18)
            for position, label in ((56, "LEFT"), (345, "RIGHT")):
                for index in range(7):
                    page.insert_text((position, 130 + index * 16), f"{label} paragraph line {index} covers a test value.", fontsize=10)
            document.new_page()
            document.save(path)
            pages, coverage = pdf_reading.read_pdf(path, lambda: None)
        text = pages[0]["text"]
        self.assertLess(text.index("LEFT paragraph line 6"), text.index("RIGHT paragraph line 0"))
        self.assertIn("RIGHT paragraph line 6", text)
        self.assertEqual(pages[1], {"page": 2, "text": ""})
        self.assertEqual(coverage["total_pages"], 2)
        self.assertEqual(coverage["unindexed_pages"], 0)


class RevisionReviewTest(unittest.TestCase):
    def test_job_uses_the_linked_original_and_only_selected_supplements(self):
        def pdf(text):
            with pymupdf.open() as document:
                document.new_page().insert_text((72, 72), text)
                return document.tobytes()

        with TemporaryDirectory() as directory, TestClient(create_app(directory, start_mail=False),
                                                           base_url="http://127.0.0.1") as client:
            original = client.post("/api/manuscripts", files={"files": ("SIM-9321.pdf", pdf("The pilot has 12 trials."))})
            self.assertEqual(original.status_code, 201, original.text)
            manuscript = original.json()
            incoming = [("files", ("SIM-9321_R1.pdf", pdf("The pilot has 30 trials."))),
                        ("files", ("Supplement A.pdf", pdf("Additional precision check."))),
                        ("files", ("Supplement B.pdf", pdf("A separate unselected attachment.")))]
            preview = client.post("/api/import/preview", files=incoming)
            self.assertEqual(preview.status_code, 200, preview.text)
            self.assertEqual(preview.json()["match"]["id"], manuscript["id"])
            linked = client.post("/api/manuscripts", data={"confirmed_match_id": manuscript["id"]}, files=incoming)
            self.assertEqual(linked.status_code, 201, linked.text)
            records = {item["name"]: item for item in linked.json()["files"]}
            revision = records["SIM-9321_R1.pdf"]
            self.assertEqual(revision["previous_file_id"], records["SIM-9321.pdf"]["id"])
            self.assertEqual(records["Supplement A.pdf"]["role"], "supplement")
            self.assertTrue(client.put("/api/settings", json={"provider": "ollama", "model": "fixture"}).is_success)

            mock_review = {"review": {"language": "English", "markdown": "# Synthetic result"}}
            with patch("reviewdesk.workflow.run_workflow", return_value=mock_review) as run:
                created = client.post(f"/api/manuscripts/{manuscript['id']}/jobs", json={
                    "file_id": revision["id"], "mode": "review", "compare_previous": True,
                    "context_file_ids": [records["Supplement A.pdf"]["id"]], "allow_ai": True,
                })
                self.assertEqual(created.status_code, 202, created.text)
                deadline = monotonic() + 4
                while monotonic() < deadline:
                    job = client.get(f"/api/jobs/{created.json()['id']}").json()
                    if job["state"] not in {"queued", "running"}:
                        break
                    sleep(.02)
                self.assertEqual(job["state"], "completed", job)
                args = run.call_args.kwargs
                self.assertEqual(args["comparison"]["previous_file"], "SIM-9321.pdf")
                self.assertIn("12 trials", args["comparison"]["changes"][0]["previous"][0]["text"])
                self.assertEqual([item["name"] for item in args["supporting"]], ["Supplement A.pdf"])

    def test_revision_evidence_and_attachment_reach_synthesis_separately(self):
        prior = [{"page": 2, "text": "The pilot includes 12 measurements. Repeatability was not evaluated."}]
        current = [{"page": 3, "text": "The pilot includes 30 measurements. The replicate variance is reported."}]
        comparison = {**revision_review.compare_versions(prior, current), "previous_file": "ABC.pdf",
                      "current_file": "ABC_R1.pdf", "prior_review": "Please evaluate repeatability."}
        self.assertFalse(comparison["limited"])
        self.assertEqual(comparison["changes"][0]["previous"][0]["page"], 2)
        self.assertEqual(comparison["changes"][0]["current"][0]["page"], 3)
        calls = {}

        def provider(_client, payload, validate, **_kwargs):
            task = payload["task"]
            calls[task] = payload
            replies = {
                "review_block": {"synopsis": "The revision reports replicate variance.", "issues": []},
                "summarize_revision": {"synopsis": "Previous p. 2 → current p. 3, 12 to 30 observations."},
                "summarize_support": {"synopsis": "Supplement p. 1 reports the instrument precision."},
                "synthesize_review": {"summary_en": "This study reports synthetic test results.", "recommendation": "minor_revision",
                                      "revision_assessment_en": "The new analysis addresses part of the previous concern."},
            }
            data = replies[task]
            self.assertTrue(validate(data))
            return data

        supporting = [{"name": "appendix.pdf", "pages": [{"page": 1, "text": "Instrument precision: synthetic data."}],
                       "total_pages": 1, "truncated": False}]
        with patch("reviewdesk.workflow._structured", side_effect=provider):
            output = workflow.run_workflow(mode="review", pages=current, settings={"provider": "ollama", "model": "test"},
                                           review_language="English", comparison=comparison, supporting=supporting)
        self.assertNotIn("Instrument precision", str(calls["review_block"]))
        synthesis = calls["synthesize_review"]
        self.assertIn("Previous p. 2", synthesis["revision_comparison"]["synopses"][0])
        self.assertNotIn("prior_review", synthesis["revision_comparison"])
        self.assertNotIn("Please evaluate repeatability", str(calls))
        self.assertEqual(synthesis["supporting_evidence"][0]["file"], "appendix.pdf")
        self.assertIn("Revision Assessment", output["review"]["markdown"])
        self.assertIn("addresses part of the previous concern", output["review"]["markdown"])
        self.assertEqual(output["review"]["recommendation"], "minor_revision")

    def test_no_text_and_unchanged_text_are_distinct(self):
        pages = [{"page": 1, "text": "A test passage."}]
        self.assertEqual(revision_review.compare_versions(pages, pages)["status"], "same_text")
        self.assertEqual(revision_review.compare_versions([], pages)["status"], "unreadable")
