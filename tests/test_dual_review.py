"""Offline tests using two simulated model endpoints and synthetic text only."""

import json
import unittest
from unittest.mock import patch

from reviewdesk import review_context, workflow as w


class DualReviewTests(unittest.TestCase):
    def exercise(self, depth, fail=False):
        text = "The calibration used three independent samples."
        config = w.engine_settings({"provider": "deepseek", "api_key": "fixture", "model": "deepseek-flash"}, "hybrid")
        finished = set()
        images = []

        def respond(name, data):
            content = data["messages"][1]["content"]
            other = w.review_dual.OTHER[name]
            if isinstance(content, list):
                images.append(name)
                content = content[0]["text"]
            payload = json.loads(content)
            task = payload["task"]
            if task == "study_map":
                self.assertEqual(name, "deepseek")
                answer = dict(objective="PLAN_ONLY", main_claim="summary")
            elif task == "review_block":
                self.assertNotIn("DRAFT_" + other, content)
                self.assertIn(text, content)
                if name == "codex":
                    self.assertNotIn("PLAN_ONLY", content)
                finished.add(name)
                answer = dict(synopsis=name, issues=[dict(page=1, quote=text, comment_en="DRAFT_" + name,
                              comment_zh="初审" + name, severity="major", kind="core")])
            elif task == "challenge_findings":
                self.assertEqual(finished, {"codex", "deepseek"})
                if fail and name == "codex":
                    raise w.codex_cli.CliError("synthetic failure")
                self.assertEqual(len(payload["findings"]), 1)
                entry = payload["findings"][0]
                self.assertEqual(entry["comment"], "DRAFT_" + other)
                answer = dict(checks=[dict(index=entry["index"], basis_zh="原文已说明", evidence_page=1,
                              evidence_quote=text, verdict="narrow" if name == "codex" else "refuted",
                              comment_zh="缩小", comment_en="Narrower")])
            elif task == "synthesize_review":
                self.assertEqual(name, "codex")
                self.assertEqual([e["comment"] for e in payload["evidence"]], ["Narrower"])
                answer = dict(summary_en="Summary.", summary_zh="摘要", recommendation="major_revision",
                              recommended_indices=[e["index"] for e in payload["evidence"]])
            elif task == "editor_check":
                self.assertEqual(name, "codex")
                answer = dict(remedy="reanalysis", hold_indices=[])
            else:
                self.fail(task)
            return json.dumps(dict(usage=dict(prompt_tokens=17, completion_tokens=4),
                                   choices=[dict(message=dict(content=json.dumps(answer)), finish_reason="stop")])).encode()

        with patch.object(w.codex_cli, "executable", return_value="fixture"), \
             patch.object(w.codex_cli, "complete", side_effect=lambda _, req, *args: respond("codex", req)), \
             patch.object(w.ChatClient, "_post", side_effect=lambda req, **kw: respond("deepseek", req)):
            result = w.run_workflow(mode="review", pages=[dict(page=1, text=text)], settings=config,
                                    review_depth=depth, allow_remote=True, review_images={1: b"sample"})
        self.assertEqual(images, ["deepseek"])
        return result

    def test_cross_review_and_usage(self):
        for depth in ("standard", "quick", "deep"):
            with self.subTest(depth=depth):
                result = self.exercise(depth)
                coverage = result["coverage"]
                dual = coverage["dual_review"]
                self.assertEqual(dual["codex"]["checked"], 1)
                self.assertEqual(dual["deepseek"]["selected"], 1)
                self.assertEqual(dual["codex"]["selected"], 0)
                pair = {item["reviewer"]: item for item in result["issues"]}
                self.assertTrue(pair["codex"]["contradicted"])
                self.assertEqual(pair["deepseek"]["initial_comment_en"], "DRAFT_deepseek")
                self.assertEqual(pair["deepseek"]["checked_by"], "codex")
                usage = coverage["api_usage"]
                self.assertEqual(usage["total"], usage["requests"] * 21)
                self.assertEqual(sum(v["total"] for v in usage["providers"].values()), usage["total"])
                for task in ("challenge_findings", "review_block"):
                    self.assertEqual(set(usage["stage_providers"][task]), {"codex", "deepseek"})
                self.assertEqual(usage["stages"]["challenge_findings"]["requests"], 2)

    def test_incomplete_cross_review_stops_before_synthesis(self):
        with self.assertRaisesRegex(w.WorkflowError, "Codex CLI 交叉复核"):
            self.exercise("standard", fail=True)

    def test_evidence_anchors(self):
        query = review_context._anchors("Table 3 estimates SOC loss of 1.25%")
        self.assertTrue(review_context._extra(query, review_context._anchors("Table 3: 1.25 %"))[1])
        self.assertFalse(review_context._extra(query, review_context._anchors("Table 4: SOC loss 11.25%"))[1])

