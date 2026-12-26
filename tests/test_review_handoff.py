"""Synthetic checks for the report snapshot shown before submission."""

import json
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from reviewdesk.app import create_app
from reviewdesk.exports import author_markdown, review_handoff
from reviewdesk.workflow import render_review


class ReviewHandoffTest(unittest.TestCase):
    def test_generated_decisions_stay_private_even_if_section_heading_is_deleted(self):
        report = {"summary_zh": "请核对样本数。", "summary_en": "Please check the sample size.",
                  "recommendation": "major_revision", "decision_reason_en": "Private rationale.",
                  "decision_reason_zh": "内部理由。"}
        for language in ("zh", "en", "bilingual"):
            with self.subTest(language=language):
                original = render_review(report, display_language=language)
                source = "\n".join(line for line in original.splitlines()
                                   if line not in ("## 给编辑的保密意见", "## Confidential Comments for the Editor"))
                preview = review_handoff(source)
                self.assertEqual(preview["author_markdown"], author_markdown(original))
                self.assertRegex(preview["author"], r"样本数|sample size")
                self.assertNotRegex(preview["author"], r"处理建议|Recommendation|内部理由|Private rationale")
                self.assertRegex(preview["editor"], r"处理建议|Recommendation")
                self.assertRegex(preview["editor"], r"内部理由|Private rationale")

    def test_pasted_labels_and_resumed_author_sections(self):
        labels = ["Reviewer Confidential Comments to Editor:", "For Editors Only:",
                  "Comments to the Editor (Confidential):", "**Reviewer's Recommendation:**",
                  "Confidential Comments to Editor (optional):", "**Final Decision:**", "保密意见：",
                  "> ## For the editor-in-chief", "- **编辑部意见**：", "给编辑的意见（保密）："]
        for label in labels:
            with self.subTest(label=label):
                source = (f"Public comment.\r\n{label}\r\nPrivate note.\r\n### Private detail\r\n"
                          "> ## Quoted heading\r\nPrivate reason.\r\nReviewer Comments to Author:\r\nPublic ending.")
                preview = review_handoff(source)
                self.assertIn("Public ending.", preview["author"])
                self.assertNotIn("Private", preview["author_markdown"])
                self.assertIn("Private reason.", preview["editor"])
                self.assertNotIn("Public", preview["editor"])

    def test_ordinary_recommendations_and_scientific_comparisons_are_kept(self):
        source = ("## Recommendations for further work\n"
                  "Recommendation 1. Please revise the method.\n"
                  "1. I recommend that the authors provide uncertainty estimates.\n"
                  "## Confidentiality of the data\n"
                  "请明确编辑流程，建议修改图注。\n"
                  r"\> 95% of the tests should pass." "\n")
        preview = review_handoff(source)
        self.assertEqual(preview["author_markdown"], source)
        self.assertIn("> 95%", preview["author"])
        self.assertEqual(preview["editor"], "")
        self.assertEqual(preview["checks"], [])

    def test_author_reminders_locate_source_lines_without_changing_content(self):
        source = ("## 总体评价\n## 主要问题\n1. demo.pdf: 原文待核验\n"
                  "2. [TODO] Check units.\n3. I recommend major revision.\n## 给编辑的保密意见\n"
                  "TODO: Private notes.\n")
        preview = review_handoff(source)
        self.assertIn("I recommend major revision.", preview["author"])
        self.assertNotIn("Private notes.", preview["author"])
        self.assertEqual(sorted(check["line"] for check in preview["checks"]), [1, 3, 3, 4, 5])
        self.assertTrue(all(check["count"] == 1 for check in preview["checks"]))
        empty = review_handoff(render_review({}, {"title": "Sample", "journal": "Demo"}))
        self.assertTrue(any("未识别" in check["label"] for check in empty["checks"]))

    def test_local_api_does_not_save_edits_and_matches_downloaded_snapshot(self):
        with TemporaryDirectory() as directory, TestClient(create_app(directory), base_url="http://127.0.0.1") as client:
            paper = client.post("/api/manuscripts", data={"metadata": json.dumps({"title": "Sample"})}).json()
            base = f"/api/manuscripts/{paper['id']}"
            draft = client.post(base + "/report", json={}).json()
            path = f"/api/artifacts/{draft['id']}"
            source = "Please add a confidence interval.\n**Recommendation** · Reject\nPrivate."
            response = client.post("/api/review-handoff", json={"markdown": source})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(client.get(path).json()["data"], draft["data"])
            self.assertIsNone(client.get(base).json()["final_review"])
            completed = client.post(base + "/complete-review", json={"markdown": source}).json()
            final = "/api/artifacts/" + completed["final_review"]["artifact_id"]
            self.assertEqual(client.get(final + "/download").text, response.json()["author_markdown"])
            self.assertEqual(client.get(final + "/download?include_editor=true").text, source)
            self.assertNotIn("Private", response.json()["author"])


if __name__ == "__main__":
    unittest.main()
