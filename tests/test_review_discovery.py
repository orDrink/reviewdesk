"""Synthetic discovery, traceability, retry and selection checks. No model calls."""
import json
from unittest import TestCase
from unittest.mock import patch

from reviewdesk import workflow as w, review_discovery as discovery

CONFIG = dict(provider="deepseek", model="deepseek-flash", api_key="fixture")
QUOTE = "The sensors were calibrated using only a single measurement day."
OTHER = "The repeat measurements used only the same calibration device."


class DiscoveryTests(TestCase):
    def test_secondary_anchor_must_be_unique_in_the_same_supplied_page(self):
        block = [{"page": 1, "text": QUOTE}, {"page": 2, "text": OTHER}]
        normalized = {i["page"]: w._normalize_quote(i["text"]) for i in block}

        def anchor(alt):
            item = dict(comment_en="Check the calibration.", page=1, quote="Incorrect transcription",
                        alternate_quote=alt)
            return w._anchor_issues([item], block, normalized, "English", recover_page=True)[0]

        self.assertFalse(anchor(OTHER)["verified"])
        self.assertFalse(anchor("The sensors")["verified"])
        self.assertEqual(anchor(QUOTE)["quote"], QUOTE)
        self.assertTrue(anchor(QUOTE)["alternate_anchor"])
        normalized[1] += " " + normalized[1]
        self.assertFalse(anchor(QUOTE)["verified"])

    def test_one_independent_extra_read_and_no_unverified_rewrite(self):
        passes = []
        def respond(client, data, **kw):
            payload = json.loads(data["messages"][1]["content"])
            task = payload["task"]
            if task == "study_map":
                reply = dict(objective="识别测量漂移", main_claim="可跨天校准",
                             replication_questions=["设备是否独立？"])
            elif task == "review_block":
                focus = payload["pass"]
                passes.append(focus)
                if focus == "science":
                    self.assertNotIn("study", payload)
                    self.assertNotIn("questions", payload)
                if focus == "replication":
                    self.assertEqual(payload["questions"], ["设备是否独立？"])
                    self.assertNotIn("study", payload)
                reply = dict(synopsis="Calibration.", issues=[] if focus != "replication" else [
                    dict(quote=QUOTE, page=1, severity="major", kind="core",
                         comment_zh="没有说明天数。", comment_en="Missing days.",
                         request_zh="补充天数", request_en="Give number of days.")])
            elif task == "check_experiments":
                reply = dict(rows=[])
            elif task == "challenge_findings":
                reply = dict(checks=[dict(index=0, verdict="narrow", basis_zh="只报告了一天",
                    comment_zh="只测了一天，跨天有效性如何检验？", comment_en="One day cannot validate drift.")])
            elif task == "synthesize_review":
                reply = dict(summary_en="Study.", summary_zh="研究。", recommendation="major_revision",
                             recommended_indices=[0],
                             final_comments=[dict(index=0, page=1, quote=QUOTE, comment_en="Invented.",
                                                  comment_zh="未验证的改写")])
            else:
                self.fail(task)
            return json.dumps(dict(choices=[dict(message=dict(content=json.dumps(reply)),
                                                  finish_reason="stop")])).encode()

        with patch.object(w.ChatClient, "_post", autospec=True, side_effect=respond):
            x = w.run_workflow(mode="review", pages=[{"page": 1, "text": QUOTE}],
                               settings=CONFIG, review_depth="standard", allow_remote=True)
        self.assertCountEqual(passes, ["science", "integrated", "replication"])
        row = x["issues"][0]
        self.assertEqual(row["comment_en"], "One day cannot validate drift.")
        self.assertEqual(row["initial_comment_en"], "Missing days.")
        self.assertEqual(row["audited_comment_en"], row["comment_en"])
        self.assertEqual(row["request_zh"], "")
        self.assertEqual(row["screening_stage"], "selected")
        self.assertEqual(x["coverage"]["screening"]["replication_selected"], 1)

    def test_split_on_output_limit_is_local_to_the_failed_group(self):
        attempted = []
        def reply(client, payload, check, **opts):
            ids = [i["index"] for i in payload["findings"]]
            attempted.append(ids)
            if len(ids) > 2 or 9 in ids:
                raise w.ModelOutputLimit("test")
            return {"checks": [{"index": i, "verdict": "keep"} for i in ids + [True, 100]]}

        with patch.object(w, "_structured", side_effect=reply):
            x = w._audit_structured(None, dict(findings=[dict(index=i) for i in [1, 3, 7, 9]]),
                                    lambda _: True, max_tokens=100)
        self.assertEqual(attempted, [[1, 3, 7, 9], [1, 3], [7, 9], [7], [9]])
        self.assertEqual([i["index"] for i in x["checks"]], [1, 3, 7, 9])
        self.assertEqual(x["checks"][-1]["verdict"], "uncertain")
        self.assertEqual(x["incomplete_checks"], 1)
        with patch.object(w, "_structured", side_effect=w.WorkflowError("offline")):
            with self.assertRaisesRegex(w.WorkflowError, "offline"):
                w._audit_structured(None, {}, None, max_tokens=100)

    def test_disjoint_outcomes_and_shuffled_reasons(self):
        items = [dict(verified=True, **extra) for extra in (
            dict(recommended=True), dict(audit_status="refuted"), dict(impact="omit"), dict(),
            dict(evidence_verdict="keep", manual_check="核对"))]
        items.append(dict(verified=False))
        cov = {}
        discovery.reasons(dict(excluded_reasons=[dict(index=False, reason_zh="错序号"),
                          dict(index=-1, reason_zh="错序号"), dict(index=1, reason_zh="与别条重复")]),
                          [0, 3], items)
        discovery.trace(items, cov, 8)
        self.assertNotIn("selection_reason", items[0])
        self.assertEqual(items[3]["selection_reason"], "与别条重复")
        self.assertEqual(cov["screening"]["duplicates"], 2)
        self.assertEqual(cov["screening"]["by_stage"], dict(
            selected=1, location=1, audit=1, ranking=1, synthesis=1, guard=1))

    def test_middle_excerpts_are_bounded(self):
        source = {1: "前" * 6000 + "中" * 2500 + "后" * 6000}
        excerpt = discovery.sample(source, {1: "main"}, 4000)
        self.assertTrue(excerpt[0]["text"].startswith("中"))
        self.assertLess(len(excerpt[0]["text"].encode()), 4000)

