"""Reading coverage, quotation grounding and article-aware routing on synthetic sources."""
import unittest
from unittest.mock import patch

from reviewdesk import article_profile as profile, review_followup as chat, workflow


class Reader:
    extended = False

    def __init__(self):
        self.read, self.last = [], None

    def complete(self, payload, **kwargs):
        if payload["task"] == "review_dialogue":
            self.last = payload
            return dict(answer="见原文", citations=[])
        if payload["task"] == "dialogue_read":
            self.read.extend(payload["passages"])
        return dict(analysis_zh="按湿度分类", citations=[])


class ArticleTests(unittest.TestCase):
    def test_complete_and_focused(self):
        source = {i: ("Section %d. " % i) + "Specific details. " * 360 for i in range(1, 19)}
        client = Reader()
        out = chat.discuss(client, source, "前沿性如何？", [], None, "")
        self.assertTrue(out["entire"])
        self.assertEqual(out["pages"], list(source))
        self.assertGreater(out["blocks"], 2)
        for n in source:
            seen = " ".join(p["text"] for p in client.read if p["page"] == n)
            self.assertEqual(seen.split(), source[n].split())
        self.assertEqual(client.last["section_notes"][-1]["last"], 18)
        client = Reader()
        out = chat.discuss(client, source, "第 3 页", [], None, "", reading="focused")
        self.assertFalse(out["entire"])
        self.assertFalse(client.read)
        self.assertEqual(client.last["text_coverage"], "excerpts")

    def test_partial_read_has_warning(self):
        out = chat.discuss(Reader(), {1: "Introduction only."}, "评价", [], None, "",
                           extraction={"truncated_pages": [1]}, total_pages=3)
        self.assertFalse(out["entire"])
        self.assertEqual(out["total_pages"], 3)
        self.assertEqual(out["risks"]["truncated_pages"], [1])

    def test_failure_does_not_silently_sample(self):
        client = Reader()
        with patch.object(client, "complete", side_effect=workflow.WorkflowError("failed")):
            with self.assertRaisesRegex(workflow.WorkflowError, "通读"):
                chat.discuss(client, {1: "a" * 20000}, "全文", [], None, "")

    def test_inline_only_and_wrong_page(self):
        refs = [dict(page=5, text="The ﬁrst\n reported value was -12 mV.")]
        self.assertEqual(chat._matches(dict(answer="“The first reported value was -12 mV”"), refs)[0]["page"], 5)
        self.assertFalse(chat._matches(dict(answer="“The first reported value was +12 mV”"), refs))
        row = dict(citations=[dict(page=2, quote="The first reported value")])
        self.assertEqual(chat._matches(row, refs)[0]["page"], 5)
        self.assertFalse(chat._matches(row, refs + [dict(refs[0], page=6)]))

    def test_identification(self):
        self.assertEqual(profile.detect({1: "In this review we classify storage methods."}), "review")
        self.assertEqual(profile.detect({1: "本文系统梳理了相关文献。"}), "review")
        self.assertEqual(profile.detect({1: "A systematic review and meta-analysis"}), "systematic")
        self.assertEqual(profile.detect({1: "A systematic review and meta-analysis"}, "research"), "research")
        self.assertEqual(profile.detect({1: "We synthesized a coating.\nReferences\nA review of coatings."}), "research")
        self.assertEqual(profile.detect({1: "Unlike previous reviews, we introduce a new method."}), "research")

    def test_full_review_routes(self):
        for selected, expected in (("auto", "review"), ("systematic", "systematic")):
            calls = []
            def reply(client, payload, **kwargs):
                calls.append(payload)
                return {"study_map": dict(objective="目标", main_claim="结论", article_type="experiment"),
                        "review_block": dict(synopsis="Summary.", issues=[]),
                        "synthesize_review": dict(recommended_indices=[], summary_en="Example.",
                                                  recommendation="undecided")}[payload["task"]]
            with patch.object(workflow.ChatClient, "complete", reply):
                result = workflow.run_workflow(mode="review", review_depth="deep", article_type=selected,
                    pages=[dict(page=1, text="In this review we classify studies by temperature.")],
                    settings=dict(provider="deepseek", model="deepseek-flash", api_key="fixture"), allow_remote=True)
            self.assertEqual(result["coverage"]["article_profile"], expected)
            self.assertEqual(result["coverage"]["review_passes"], ["integrated", "results"])
            self.assertIn("synthesis", calls[-1]["instruction"])
            for payload in calls:
                self.assertIn("narrative review" if expected == "review" else "screening and bias", payload["instruction"])

