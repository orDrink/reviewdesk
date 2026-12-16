"""Synthetic cross-page evidence and revision bundle regression tests."""
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pymupdf

from reviewdesk import pdf_reading as pdf, reports, review_context as context, storage, workflow as w


class BundleTests(unittest.TestCase):
    def test_line_numbers_removed_from_prose_and_highlights_only(self):
        with pymupdf.open() as doc:
            pg = doc.new_page()
            for n in range(1, 11):
                pg.insert_text((20, 50 + 18*n), str(n), fontsize=9)
            pg.insert_text((98, 72), "The sample size was")
            pg.insert_text((98, 92), "24 independent tiles.")
            pg.insert_text((105, 200), "12")
            meta = {}
            text = pdf.page_text(pg, scientific=True, diagnostics=meta)
            self.assertEqual(meta["removed"], 10)
            self.assertIn("sample size was 24 independent", " ".join(text.split()))
            self.assertIn("12", text)
            data = SimpleNamespace(_pdf=lambda _: nullcontext(doc), _pdf_page=lambda d, n: d[n-1])
            boxes = storage.Storage.locate_quote(data, "file", 1, "sample size was 24 independent")
            self.assertEqual(len(boxes), 2)
            self.assertTrue(all(x[0] > .14 for x in boxes))
            self.assertFalse(storage.Storage.locate_quote(data, "file", 1, "sample size was 25 independent"))

    def test_section_markers_and_limits(self):
        with TemporaryDirectory() as tmp, pymupdf.open() as doc:
            path = Path(tmp) / "fixture.pdf"
            for label in ["Revised manuscript (marked up)", "Revised manuscript (unmarked, editable source file)",
                          "Response to reviewers", "Supplementary material"]:
                page = doc.new_page()
                page.insert_text((6, 14), label)
                page.insert_text((95, 98), "Response to reviewers" if page.number != 3 else "Click here to access/download")
            doc.save(path)
            _, stats = pdf.read_pdf(path, lambda: None)
            self.assertEqual([row["role"] for row in stats["document_sections"]],
                             ["marked", "clean", "response", "supplement"])
            self.assertEqual(stats["attachment_link_pages"], [4])
            self.assertEqual(pdf._section([pdf.Line(125, 230, 315, 240, "Response to reviewers")]), "")

    def test_do_not_drop_unrelated_marked_pages(self):
        data = {1: "A different section of this paper.", 2: "Methods based on reference standards.",
                3: "Reviewer objection.", 4: "Parameters."}
        coverage = {"document_sections": [{"page": n, "role": k} for n, k in enumerate(
            ("marked", "clean", "response", "supplement"), 1)]}
        main, _, reply = context.prepare(data, coverage)
        self.assertEqual(list(main), [1, 2, 4])
        self.assertEqual(list(reply), [3])
        self.assertNotIn("duplicate_marked_pages", coverage)
        self.assertEqual(context.prepare({1: "Reply"}, {"document_sections": [{"page": 1, "role": "response"}]})[0],
                         {1: "Reply"})

    def test_duplicate_sections_and_figures_keep_physical_numbers(self):
        text = " ".join("specimen" + chr(97+i//26) + chr(97+i%26) for i in range(100))
        data = {1: "Cover", 2: text + " Old words.", 3: text, 4: "Response.", 5: "Figure", 6: "Figure"}
        coverage = {"document_sections": [{"page": n, "role": k} for n, k in enumerate(
            ("cover", "marked", "clean", "response", "figure"), 1)], "figure_only_pages": [5, 6]}
        main, _, reply = context.prepare(data, coverage, images={6})
        self.assertEqual(list(main), [3, 6])
        self.assertEqual(list(reply), [4])
        self.assertEqual(coverage["duplicate_marked_pages"], [2])
        self.assertEqual(coverage["unseen_figure_pages"], [5])
        self.assertEqual(data[2], text + " Old words.")
        images = w.select_page_images([{"page": n, "text": t} for n, t in data.items()],
                                      coverage, lambda n: b"png", lambda: None)
        self.assertEqual(set(images), {3, 5, 6})

    def test_reply_cannot_crowd_out_methods_and_table(self):
        source = {3: "We used five-fold cross-validation.", 14: "Table 1. MAE and RMSE are reported."}
        replies = {i: "No cross-validation and no error metrics such as MAE or RMSE." for i in range(18, 46)}
        evidence = [{"index": 0, "page": 2, "comment": "No cross-validation or error metrics are reported."}]
        checks = context.cross_checks(evidence, source, replies)
        self.assertEqual({c["page"] for c in checks if c["role"] == "main"}, {3, 14})
        self.assertLessEqual(sum(c["role"] == "reviewer_response" for c in checks), 1)
        self.assertFalse(context.cross_checks(evidence, source, replies, budget=50))

    def test_final_audit_rejects_refuted_claim_and_keeps_manual_notes(self):
        pages = [{"page": 1, "text": "Abstract. Runtime was short."},
                 {"page": 2, "text": "Computations used an Intel processor with 32 GB RAM."},
                 {"page": 3, "text": "Response to reviewers. No hardware information."}]
        extraction = {"document_sections": [{"page": 3, "role": "response"}]}
        calls = []

        def reply(client, payload, validate, **kwargs):
            calls.append(payload["task"])
            self.assertEqual([p["page"] for p in payload["source"]], [1, 2])
            if payload["task"] == "review_block":
                return {"synopsis": "Sample", "issues": [
                    {"page": 1, "quote": "Runtime was short.", "comment_en": "Hardware was not reported.",
                     "severity": "major"}]}
            self.assertIn(2, [c["page"] for c in payload["cross_checks"]])
            return {"summary_en": "Study", "recommendation": "reject", "recommended_indices": [0],
                    "contradicted_indices": [0, False, -1, "1"]}

        with patch.object(w, "_structured", side_effect=reply):
            result = w.run_workflow(mode="review", pages=pages, extraction=extraction, allow_remote=True,
                                    settings={"provider": "deepseek", "model": "deepseek-flash", "api_key": "fixture"})
        self.assertEqual(calls, ["review_block", "synthesize_review"])
        self.assertEqual(result["coverage"]["reviewed_pages"], 2)
        self.assertFalse(result["coverage"]["full_text_check"])
        self.assertEqual(result["coverage"]["contradicted_issues"], 1)
        self.assertEqual(result["review"]["recommendation"], "undecided")
        self.assertFalse(result["review"]["major_comments"])
        view = reports.candidate_review(
            {"kind": "review", "file_id": "test", "data": {**result["review"], "issues": result["issues"]}},
            {"annotations": [{"id": "one", "source": "manual", "file_id": "test", "comment": "Retain this note."}]})
        self.assertEqual([item["source"] for item in view["issues"]], ["manual"])

