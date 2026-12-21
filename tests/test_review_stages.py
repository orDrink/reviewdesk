"""Synthetic tests for v0.2 structured reviewing. No live accounts or private material."""
from collections import OrderedDict
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

from reviewdesk import pdf_reading as pdf, reports, review_context, review_stages as stages, storage, workflow as w
from reviewdesk.app import Desk


CONFIG = dict(provider="deepseek", model="deepseek-flash", api_key="fixture")
QUOTE = "The calibration included three independent replicates."
PAGES = [dict(page=1, text=QUOTE), dict(page=2, text="A blinded comparison used an independent cohort.")]


class StructuredTests(TestCase):
    def review(self, depth, hold=False):
        calls, images = [], []
        def post(_client, req, **kwargs):
            body = req["messages"][1]["content"]
            if isinstance(body, list):
                body = body[0]["text"]
                images.append(json.loads(body)["pass"])
            payload = json.loads(body)
            task = payload["task"]
            calls.append(task)
            self.assertNotIn("PRIVATE_HISTORY", body)
            if task == "study_map":
                a = dict(objective="问题", design="方法", main_claim="结论", priority_pages=[2, 99, True, 2])
            elif task == "review_block":
                a = dict(synopsis="Comparison", issues=[dict(page=1, quote=QUOTE, comment_en="Concern.",
                         comment_zh="证据问题", severity="major", kind="core")])
            elif task == "check_experiments":
                a = dict(rows=[dict(index=0, slot=0, sample_zh="同一样本", observed_zh="重复测量",
                              condition="three independent replicates", hypothesis_zh="校准可靠",
                              relation="limited",limit_zh="需检验重复性")])
            elif task == "challenge_findings":
                self.assertEqual(payload["findings"][0]["experiment"]["condition"], "three independent replicates")
                a = dict(checks=[dict(index=0, verdict="keep", basis_zh="依据")])
            elif task == "editor_check":
                self.assertNotIn("recommendation", payload)
                self.assertIn(QUOTE, payload["evidence"][0]["context"])
                a = dict(remedy="reanalysis", hold_indices=[0, 0, True, 99] if hold else [])
            elif task == "synthesize_review":
                a = dict(summary_en="Summary.", summary_zh="摘要", recommended_indices=[0],
                         recommendation="major_revision")
            else:
                self.fail(task)
            return json.dumps({"usage": {"prompt_tokens": 20, "completion_tokens": 4,
                              "prompt_tokens_details": {"cached_tokens": 7}},
                              "choices": [{"message": {"content": json.dumps(a)}, "finish_reason": "stop"}]}).encode()
        with patch.object(w.ChatClient, "_post", autospec=True, side_effect=post):
            output = w.run_workflow(mode="review", pages=PAGES, settings=CONFIG, review_depth=depth,
                                    allow_remote=True, extraction={"math_pages": [1]},
                                    comparison={"prior_review": "PRIVATE_HISTORY", "changes": []},
                                    image_renderer=lambda n: b"fake png")
        cov = output["coverage"]
        self.assertEqual(cov["api_usage"]["total"], 24 * len(calls))
        self.assertEqual(cov["api_usage"]["cached"], 7 * len(calls))
        self.assertEqual(cov["api_usage"]["requests"], len(calls))
        self.assertEqual(images, ["quantitative" if depth == "deep" else "integrated"])
        self.assertNotIn("PRIVATE_HISTORY", json.dumps(output))
        return output, calls

    def test_modes_and_usage(self):
        for depth, count in [("quick", 2), ("standard", 7), ("deep", 10)]:
            with self.subTest(depth=depth):
                output, calls = self.review(depth)
                self.assertEqual(len(calls), count)
                self.assertEqual(output["coverage"]["recommended_issues"], 1)
                if depth != "quick":
                    self.assertIn("science", output["coverage"]["review_passes"])
                    self.assertEqual(output["coverage"]["study_map"]["priority_pages"], [2])
                    self.assertEqual(output["coverage"]["audit_counts"], dict(keep=1))

    def test_editor_withholds_finding(self):
        result, _ = self.review("deep", True)
        self.assertTrue(result["issues"][0]["editor_hold"])
        self.assertEqual(result["review"]["recommendation"], "undecided")
        self.assertFalse(result["review"]["major_comments"])
        self.assertEqual(result["coverage"]["recommended_issues"], 0)

    def test_vision_requires_remote_authorization(self):
        with self.assertRaises(w.WorkflowError):
            w.run_workflow(mode="review", pages=PAGES, settings=CONFIG, review_depth="deep",
                           image_renderer=lambda n: self.fail("unexpected rendering"))

    def test_retry_is_counted_without_fabricating_tokens(self):
        c = w.ChatClient(CONFIG, True)
        raw = b'{"usage":{"prompt_tokens":10,"completion_tokens":5,"prompt_cache_hit_tokens":3}}'
        with patch.object(c, "_post", side_effect=[HTTPError(c.url, 522, "", {}, None), raw]), \
                patch.object(c, "_wait_before_retry"):
            self.assertEqual(c._post_completion({}, float("inf"), "review_block"), raw)
        counts = c.usage.summary()
        self.assertEqual([counts[k] for k in ("requests", "reported", "total", "cached")], [2, 1, 15, 3])

    def test_challenge_needs_exact_counterevidence(self):
        issues = [dict(verified=True, comment="old", comment_zh="旧") for i in range(5)]
        evidence = [dict(index=i, page=1, comment="Calibration replicates", quote=QUOTE) for i in range(5)]
        rows = [dict(index=0, verdict="keep"), dict(index=1, verdict="duplicate", duplicate_of=0),
                dict(index=2, verdict="refuted", evidence_page=1, evidence_quote="Imaginary evidence"),
                dict(index=3, verdict="refuted", evidence_page=1, evidence_quote=QUOTE),
                dict(index=4, verdict="narrow", comment_zh="边界", comment_en="Scope")]
        coverage = {}
        stages.audit(None, lambda *a, **kw: dict(checks=rows), issues, evidence, {1: QUOTE}, {1: "main"},
                     {}, {}, coverage, "standard", lambda msg: None, [], True)
        self.assertEqual(coverage["audit_counts"], dict(keep=1, duplicate=1, uncertain=1, refuted=1, narrow=1))
        self.assertTrue(issues[3]["contradicted"])
        self.assertFalse(issues[2].get("contradicted"))
        self.assertEqual(issues[4]["comment"], "Scope")

    def test_one_passage_can_address_several_same_page_concerns(self):
        found = review_context.cross_checks([dict(index=i, page=1, comment="No calibration replicates.")
                                              for i in (0, 3)], {1: QUOTE}, {})
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["also_for"], [3])

    def test_page_repair_requires_unique_verbatim_quote_within_block(self):
        items = [dict(page=2, quote=QUOTE, comment_en="Test")]
        normalized = {p["page"]: w._normalize_quote(p["text"]) for p in PAGES}
        def anchor(pages, index):
            return w._anchor_issues(items, pages, index, "English", recover_page=True)[0]
        repaired = anchor(PAGES, normalized)
        self.assertEqual((repaired["page"], repaired["reported_page"]), (1, 2))
        self.assertFalse(anchor(PAGES[1:], normalized)["verified"])
        self.assertFalse(anchor(PAGES, {**normalized, 3: normalized[1]})["verified"])

    def test_tables_and_mean_rounding(self):
        lines = [pdf.Line(left, y*14, left+50, y*14+10, word)
                 for y, row in enumerate([["Label","Count","Mean","Error"],["Alpha","10","12","1"],
                                          ["Beta","20","12","2"]]) for left,word in zip((50,150,320,460),row)]
        rows = list(pdf._spanning_tables(lines, 300, 600))
        self.assertEqual(len(rows), 3)
        pairs = stages.table_pairs([dict(page=3, text="\n".join(line.text for line in rows))])
        self.assertEqual(pairs[0]["equal_columns_counting_label_as_1"], [3])
        def hints(total):
            return stages.quantitative_leads([dict(page=1, text=f"35 cases with mean duration of 12 h.\n35  {total}  time")])
        self.assertTrue(hints(375))
        self.assertFalse(hints(423))

    def test_join_only_at_line_break(self):
        first = ((80, 1, 120, 10, "experi-", 0, 0, 3), "experi-")
        second = ((10, 11, 45, 20, "mental", 0, 1, 0), "mental")
        self.assertEqual(len(storage._locate_words([first, second], "experimental")), 2)
        self.assertFalse(storage._locate_words([first, second, first, second], "experimental"))

    def test_arithmetic_survives_empty_model_selection_without_becoming_a_claim(self):
        def respond(client, payload, validate, **kwargs):
            return {"study_map": {"objective": "目标", "main_claim": "结论"},
                    "review_block": {"synopsis": "Example.", "issues": []},
                    "synthesize_review": {"recommended_indices": [], "summary_en": "Example.",
                                          "recommendation": "undecided"}}[payload["task"]]
        pages = [dict(page=1, text="35 cases with mean duration of 12 h.\n35  375  time")]
        with patch.object(w, "_structured", side_effect=respond):
            result = w.run_workflow(mode="review", pages=pages, settings=CONFIG, review_depth="standard",
                                    allow_remote=True)
        self.assertEqual(result["coverage"]["arithmetic_checks"][0]["page"], 1)
        self.assertFalse(result["issues"])

    def test_no_auto_selection_from_private_notes_with_no_ai_candidates(self):
        artifact = dict(kind="review", file_id=1, data=dict(coverage=dict(review_depth="standard"),
                        issues=[], language="English"))
        manuscript = dict(annotations=[dict(id=2, file_id=1, source="manual", severity="major", comment="Note")])
        self.assertFalse(reports.candidate_review(artifact, manuscript)["selected"])

    def test_cache_is_copy_on_read_and_observes_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.pdf"
            path.write_bytes(b"fixture")
            desk = object.__new__(Desk)
            desk.lock, desk.read_cache = threading.RLock(), OrderedDict()
            desk.library = SimpleNamespace(file_path=lambda f: path)
            file = dict(id="x", kind="pdf")
            renders = []
            def read(*args, **kwargs):
                renders.append(True)
                return [dict(page=1, text="Source")], {"extracted_chars": 6}
            desk.pdf_call = read
            desk.review_source(file, lambda: None)[0][0]["text"] = "Edited"
            pages, c = desk.review_source(file, lambda: None)
            self.assertTrue(c["read_cache_hit"])
            self.assertEqual(pages[0]["text"], "Source")
            path.write_bytes(b"new source")
            desk.review_source(file, lambda: None)
            self.assertEqual(len(renders), 2)

    def test_decision_guards(self):
        original = {"recommendation": "reject"}
        chosen = [dict(severity="minor", kind="presentation")]
        self.assertEqual(stages.guard_decision(original, chosen, {})["recommendation"], "minor_revision")
        self.assertEqual(stages.guard_decision(original, [], {})["recommendation"], "undecided")
        self.assertEqual(stages.guard_decision({"recommendation":"accept"}, [], {"missing_pages":[3]})["recommendation"],
                         "undecided")
