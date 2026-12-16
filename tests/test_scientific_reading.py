"""Synthetic paper evidence, local OCR isolation and consent for optional page images."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pymupdf

from reviewdesk import local_ocr, pdf_reading as pdf, workflow as w


class ScientificReadingTest(unittest.TestCase):
    def test_preserves_scripts_and_fraction_position(self):
        def span(text, x, y=10, size=10):
            return {"text": text, "size": size, "origin": (x, y), "bbox": (x, y-5, x+5, y)}
        used = set()
        result = pdf._span_text([span("z", 1), span("2", 6, 6, 6), span("=Q", 11),
                                 span("n", 16, 12, 7), span(" ", 21), span("t", 26)], [(22, 10)], used)
        self.assertEqual(result, "z^{2}=Q_{n}/t")
        self.assertEqual(used, {(22, 10)})

    def test_image_formula_and_scan_warning_preserve_physical_pages(self):
        with TemporaryDirectory() as tmp, pymupdf.open() as src, pymupdf.open() as doc:
            f = Path(tmp) / "article.pdf"
            image = src.new_page(width=200, height=50)
            image.insert_text((12, 18), "E = mc2")
            png = image.get_pixmap().tobytes()
            page = doc.new_page()
            page.insert_text((25, 90), "Equation shown below.")
            page.insert_image((50, 150, 250, 200), stream=png)
            page.insert_text((430, 180), "(3)")
            doc.new_page().insert_image(pymupdf.Rect(0, 0, 590, 840), stream=png, keep_proportion=False)
            doc.save(f)
            regions = {}
            pages, coverage = pdf.read_pdf(f, lambda: None, regions=regions)
            self.assertEqual(coverage["formula_image_pages"], [1])
            self.assertEqual(regions[1][0][2], "(3)")
            self.assertIn(b"PNG", pdf.render_region(f, 1, regions[1][0][1])[:8])
            self.assertEqual(regions[2][0][0], "scan")
            with patch.object(local_ocr, "interpreter", return_value=None):
                local_ocr.enhance(pages, coverage, regions, None, lambda: None)
            self.assertTrue(coverage["ocr_unavailable"])
            self.assertEqual(pages[1]["text"], "")

    def test_conflicting_formulas_are_withheld_and_scan_is_labelled(self):
        pages = [{"page": 1, "text": "Intro"}, {"page": 2, "text": ""}]
        coverage = {"extracted_chars": 5}
        regions = {1: [("formula", (), "(1)"), ("formula", (), "(2)")], 2: [("scan", (), "")]}
        with patch.object(local_ocr, "interpreter", return_value="synthetic"), \
                patch.object(local_ocr.Reader, "recognize", side_effect=["x=a+b\nx=a-b", "E=mc^2\nE=mc^2",
                                                                         "Scanned page with results."]):
            local_ocr.enhance(pages, coverage, regions, lambda *a: b"", lambda: None)
        self.assertEqual(coverage["ocr_pages"], [2])
        self.assertEqual(coverage["ocr_failed_pages"], [1])
        self.assertNotIn("x=a", pages[0]["text"])
        self.assertIn("E=mc^2", pages[0]["text"])
        self.assertIn("[Page OCR, unverified]", pages[1]["text"])
        self.assertEqual(coverage["extracted_chars"], sum(len(p["text"]) for p in pages))

    def test_space_tolerance_only_on_ocr_scans(self):
        value = "The model achieved a gain of 20 percent."
        quote = {"page": 1, "quote": value, "comment": "Should check data."}
        for prefix, ok in [("", False), ("[Page OCR, unverified]\n", True)]:
            source = prefix + value.replace("achieved a", "achieveda")
            block = [{"page": 1, "text": source}]
            issue, = w._anchor_issues([quote], block, {1: w._normalize_quote(source)}, "English")
            self.assertEqual(issue["verified"], ok)
            self.assertEqual(issue["ocr_quote"], ok)
            wrong = {**quote, "quote": value.replace("20", "50")}
            self.assertFalse(w._anchor_issues([wrong], block, {1: w._normalize_quote(source)}, "English")[0]["verified"])


class ReviewContextTest(unittest.TestCase):
    settings = {"provider": "deepseek", "model": "deepseek-flash", "api_key": "fake-test-key"}

    def test_full_context_and_audit_only_accept_known_indices(self):
        pages = [{"page": i, "text": f"Evidence for page {i}.\n" + "Synthetic data. " * 300} for i in range(1, 5)]
        calls = []

        def run(_client, payload, validate, **_kwargs):
            calls.append(payload["task"])
            self.assertEqual([item["page"] for item in payload["source"]], [1, 2, 3, 4])
            if payload["task"] == "review_block":
                return {"synopsis": "Sample", "issues": [
                    {"page": 2, "quote": "Evidence for page 2.", "comment": "First"},
                    {"page": 3, "quote": "Evidence for page 3.", "comment": "Second"},
                    {"page": 3, "quote": "Made up quote.", "comment": "Invalid"}]}
            return {"summary_en": "Study.", "recommendation": "major_revision",
                    "recommended_indices": [1, False, 2, 77, 1],
                    "final_comments": [{"index": 1, "page": 3, "quote": "Evidence for page 3.", "comment_zh": "核查",
                                        "comment_en": "Checked."},
                                       {"index": 1, "page": 4, "quote": "other", "comment_zh": "错位", "comment_en": "Other."}]}

        with patch.object(w, "_structured", side_effect=run):
            out = w.run_workflow(mode="review", pages=pages, settings=self.settings, allow_remote=True)
        self.assertEqual(calls, ["review_block", "synthesize_review"])
        self.assertEqual(out["coverage"]["recommended_issues"], 1)
        item, = [i for i in out["issues"] if i["recommended"]]
        self.assertEqual((item["page"], item["quote"], item["comment_en"]), (3, "Evidence for page 3.", "Checked."))

    def test_images_only_for_the_review_block_and_approved_endpoint(self):
        requests = []

        def record(client, data, **kwargs):
            requests.append(data)
            return json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode()

        with patch.object(w.ChatClient, "_post", record):
            client = w.ChatClient(self.settings, True)
            payload = {"task": "review_block", "source": [{"page": 2, "text": "test"}]}
            client.complete(payload)
            client.review_images = {1: b"excluded", 2: b"included"}
            client.complete(payload)
            client.complete({"task": "synthesize_review"})
            self.assertIsInstance(requests[0]["messages"][1]["content"], str)
            parts = requests[1]["messages"][1]["content"]
            self.assertEqual([item["type"] for item in parts], ["text", "text", "image_url"])
            self.assertNotIn("image_url", str(requests[2]))
            with self.assertRaises(w.WorkflowError):
                w.run_workflow(mode="review", pages=payload["source"], settings=self.settings,
                               review_images={2: b"private"}, allow_remote=False)
            with self.assertRaises(w.WorkflowError):
                w.run_workflow(mode="review", pages=payload["source"],
                               settings={**self.settings, "base_url": "https://fixture.invalid/v1"},
                               review_images={2: b"private"}, allow_remote=True)
        self.assertEqual(len(requests), 3)

    def test_select_page_images_limits_and_prioritizes(self):
        pages = [{"page": n, "text": "test"} for n in range(1, 31)]
        result = w.select_page_images(pages, {"math_pages": [29], "ocr_failed_pages": [30]},
                                      lambda n: b"image", lambda: None)
        self.assertEqual(len(result), w.MAX_VISION_PAGES)
        self.assertEqual(list(result)[:2], [30, 29])

    def test_reasoning_limit_uses_same_context_in_fast_mode_once(self):
        requests = []

        def record(client, data, **kwargs):
            requests.append(data)
            finish = "length" if len(requests) == 1 else "stop"
            return json.dumps({"choices": [{"finish_reason": finish, "message": {"content": "{}"}}]}).encode()

        with patch.object(w.ChatClient, "_post", record):
            client = w.ChatClient(self.settings, True)
            client.complete({"task": "review_block", "source": [{"page": 1, "text": "evidence"}]})
        self.assertEqual([item["thinking"]["type"] for item in requests], ["enabled", "disabled"])
        self.assertEqual(requests[0]["messages"], requests[1]["messages"])

    def test_evidence_sampling_reaches_late_results(self):
        issues = [{"verified": True, "kind": "core", "severity": "major", "page": n, "comment_en": "Finding",
                   "quote": "Exact passage.", "category": "math"} for n in range(1, 81)]
        self.assertEqual(w._review_evidence(issues)[-1]["page"], 80)

