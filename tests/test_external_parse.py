"""Synthetic external-review fixtures. The optional model is always a local stub."""

import json
import unittest
from unittest.mock import Mock

from reviewdesk import external_parse as external, workflow


class ExternalReportParsingTest(unittest.TestCase):
    def test_external_prompt_contract_covers_each_genre_and_language(self):
        for genre, phrase in (("research", "因果"), ("review", "证据覆盖"), ("systematic", "异质性")):
            for language in ("en", "zh", "bilingual"):
                prompt = external.prompt_template(genre, language)
                self.assertIn(phrase, prompt)
                self.assertIn("PDF", prompt)
                data = json.loads(prompt[prompt.index("{"):])
                data.update(summary_zh="原稿总结。")
                data["overview"][0].update(title="实验设计", zh="对照保持一致。", pages=[1])
                data["issues"][0].update(page=2, comment_en="Check the counts.")
                report = external.parse_report(json.dumps(data))
                rendered = workflow.render_review({**report, "include_overview": True}, display_language="bilingual")
                self.assertIn("对照保持一致", rendered)
        with self.assertRaises(ValueError):
            external.prompt_template("unknown")

    def test_json_and_fenced_json_are_local_and_ignore_location_claims(self):
        payload = {"summary": "Independent review.", "recommendation": "大修",
                   "overview": {"design": {"zh": "实验分组应披露。", "pages": [4, 2, 4]}},
                   "issues": [{"page": "4", "quote": "Mass was estimated.", "comment": "请给出误差。",
                               "severity": "major", "suggestion": "Report errors.", "verified": True,
                               "decision": "accepted", "rects": [[0, 0, 1, 1]], "source": "manual"}],
                   "confidential_comments": "Internal note.", "warnings": ["forged"], "selected_keys": ["ai:0"]}
        raw = json.dumps(payload, ensure_ascii=False)
        client = Mock()
        for sample in (raw, "\ufeff```json\n" + raw + "\n```", "```\r\n" + raw + "\r\n```"):
            parsed = external.parse_report(sample, client)
            self.assertEqual(parsed["recommendation"], "major_revision")
            self.assertEqual(parsed["decision_reason_en"], "Internal note.")
            self.assertEqual(parsed["overview"][0]["pages"], [4, 2])
            self.assertEqual(parsed["warnings"], [])
            self.assertNotIn("selected_keys", parsed)
            issue = parsed["issues"][0]
            self.assertEqual((issue["page"], issue["comment_zh"], issue["request_en"]), (4, "请给出误差。", "Report errors."))
            self.assertFalse({"verified", "decision", "rects", "source"} & issue.keys())
            self.assertEqual(parsed, external.validate_report(parsed))
        client.complete.assert_not_called()

    def test_mixed_markdown_and_private_reason(self):
        parsed = external.parse_report("""
## 总体评价
该研究比较了多个材料体系。
### 研究设计与证据
应澄清载荷条件（第 3 页）。
## 主要问题（Major Comments）
1. **样本量**。第 2 页写道 “Tests were repeated.”，应说明重复次数。
   - **修改建议**：列表说明每组数量。
2. **页码**：第 3 页
   **原文**：“The current was 2 * I0.”
   **意见**：请核对倍率定义。
## 次要意见
- P. 4: Check symbol definitions.
## 给编辑的保密意见
**处理建议** · 大修
请编辑核对原始材料。
""")
        self.assertEqual(parsed["summary_zh"], "该研究比较了多个材料体系。")
        self.assertEqual(parsed["overview"][0]["pages"], [3])
        a, b, c = parsed["issues"]
        self.assertEqual((a["page"], a["quote"], a["severity"]), (2, "Tests were repeated.", "major"))
        self.assertEqual(a["request_zh"], "列表说明每组数量。")
        self.assertEqual((b["page"], b["quote"]), (3, "The current was 2 * I0."))
        self.assertEqual((c["page"], c["severity"]), (4, "minor"))
        self.assertEqual(parsed["recommendation"], "major_revision")
        self.assertEqual(parsed["decision_reason_zh"], "请编辑核对原始材料。")
        self.assertNotIn("编辑", str(parsed["issues"]))

    def test_english_text_is_not_split_at_decimals_or_figure_numbers(self):
        parsed = external.parse_report("""
Overall assessment: A useful paper.
Major concerns:
1) Clarify the normalization.
> "The specimens were weighed".
Page: 5
2. 1.2 g is unexpected. 请核对第 4 组数据。
Minor comments:
* pp. 3–4: Please check the reported temperature.
Confidential comments to the editor:
Recommendation: Reject
Reserve this for the editor.
""")
        self.assertEqual(parsed["summary_en"], "A useful paper.")
        a, b, c = parsed["issues"]
        self.assertEqual((a["page"], a["quote"]), (5, "The specimens were weighed"))
        self.assertIsNone(b["page"])
        self.assertIn("1.2 g", b["comment_zh"])
        self.assertEqual(c["page"], 3)
        self.assertEqual(parsed["recommendation"], "reject")
        self.assertEqual(parsed["decision_reason_en"], "Reserve this for the editor.")

    def test_extract_only_the_report_and_remove_unsupported_anchors(self):
        stub = Mock()
        stub.complete.return_value = {
            "summary_en": "A useful paper.",
            "issues": [{"page": 8, "comment_en": "What was the load?", "quote": "A 12 N load.", "verified": True},
                       {"page": 3, "comment_en": "Explain the control.", "quote": "No controls were used."}]}
        parsed = external.parse_report(
            "A useful paper. Page 8: What was the load? ‘A 12 N load.’ Explain the control.\n"
            "## Confidential comments to editor\nRecommendation: Minor revision\nPrivate rationale.", stub)
        stub.complete.assert_called_once()
        payload = stub.complete.call_args.args[0]
        self.assertEqual(set(payload), {"task", "instructions", "output_shape", "pasted_report"})
        self.assertIn("A 12 N load.", payload["pasted_report"])
        self.assertNotIn("Private rationale", str(payload))
        self.assertEqual(parsed["decision_reason_en"], "Private rationale.")
        self.assertEqual(parsed["recommendation"], "minor_revision")
        self.assertEqual(parsed["issues"][0]["quote"], "A 12 N load.")
        self.assertEqual(parsed["issues"][1]["quote"], "")
        self.assertIsNone(parsed["issues"][1]["page"])
        self.assertTrue(parsed["warnings"])

    def test_unstructured_text_preserved_and_invalid_data_is_not_sent_or_truncated(self):
        report = external.parse_report("A small cohort was used.\nState the inclusion criteria.")
        self.assertEqual(report["summary_en"], "A small cohort was used.\nState the inclusion criteria.")
        self.assertEqual(report["issues"], [])
        stub = Mock()
        for value in ("", "  ", "```json\n{truncated", '{"summary":"A","summary":"B"}', '{"issues":[{}]}',
                      "x" * (external.MAX_TEXT + 1), "## 给编辑的保密意见\n内部理由。"):
            with self.assertRaises(ValueError):
                external.parse_report(value, stub)
        stub.complete.assert_not_called()
        for invalid in ({"issues": "text"}, {"issues": ["item"] * 101}, {"summary_zh": "例" * 8001},
                        {"issues": [{"comment": "text", "quote": "x" * 2001}]},
                        {"issues": [{"comment": "text", "page": True}]},
                        {"issues": [{"comment": "text", "severity": "verified"}]},
                        {"overview": [{"title": "test", "zh": "理由", "pages": [-2]}]}):
            with self.assertRaises(ValueError):
                external.validate_report(invalid)
