"""Synthetic author challenges. No private reviews and no network."""
from unittest import TestCase
from unittest.mock import Mock
from reviewdesk import review_reasoning as rr, review_facts, review_design


QUOTE = "The cells were cycled at 20 °C under fixed pressure."
ERROR = "The test was performed at 65 °C"
REASON = "报告的是二十摄氏度，意见将另一项测试的温度当作该实验温度。"


class ReviewReasoningTests(TestCase):
    def setUp(self):
        self.ref = dict(index=0, page=1, quote=QUOTE, comment=ERROR, severity="major", kind="core")
        self.issue = dict(self.ref, comment_zh="该试验在六十五摄氏度进行。", comment_en=ERROR,
                          verified=True, recommended=True, recommendation_rank=0)
        self.case = dict(passages=[dict(page=1, text=QUOTE), dict(page=2, text="The reference used 45 °C.")])
        self.coverage = dict(opposition=dict(requested=1, records=[], held=0),
                             comparison_check=dict(checked=1, held=0))
        self.client = Mock()
        self.first = dict(id=0, outcome="conflict", reason_zh=REASON, false_text=ERROR, quote=QUOTE)
        self.second = dict(id="0", reason_zh=REASON, false_text=ERROR)

    def run_check(self, first, second=None):
        self.client.complete.side_effect = [dict(rows=[first]), dict(rows=[second])]
        chosen = [self.issue]
        rr.finish(self.client, [self.issue], chosen, {1: QUOTE}, self.coverage)
        return chosen

    def test_control_has_own_page_and_anchor(self):
        card = {}
        rr.bind(card, self.case, dict(arm="cells", control_slot=1, control="45 °C", inference="intervention"),
                self.case["passages"][0])
        self.assertEqual((card["control_page"],card["arm"]), (2,"cells"))

    def test_wrong_arm_and_out_of_case_control_rejected(self):
        for slot in (-1, True, 0, 99):
            card = {}
            rr.bind(card, self.case, dict(arm="65 °C",control_slot=slot,control="45 °C",inference=[]),
                    self.case["passages"][0])
            self.assertEqual(card["arm"], "")
            self.assertNotIn("control_page",card)

    def test_failed_label_removed_before_challenge(self):
        card = dict(index=0,image_page=1,detail_zh="图5中的数据点",observed_zh="不可靠")
        self.ref["experiment"] = card
        self.coverage.update(fact_review=dict(items=[card]))
        rr.prepare({1:"Figure 2. Test results"}, [self.issue], [self.ref], self.coverage)
        self.assertNotIn("experiment", self.ref)
        self.assertTrue(self.ref["unverified_image"])
        self.assertNotIn("detail_zh",card)
        self.assertTrue(self.coverage["fact_review"]["early_check"])

    def test_retry_contains_no_image_or_visual_field(self):
        p = review_facts.packet([self.ref],[self.issue],{1:QUOTE},{})
        p["image_pages"]=[1]
        p["cases"][0]["image_page"]=1
        retry=review_facts.recovery(p)
        self.assertEqual(retry["image_pages"],[])
        self.assertNotIn("image_page",retry["cases"][0])
        self.assertEqual(p["image_pages"],[1])

    def test_single_objection_does_not_block(self):
        self.assertTrue(self.run_check(self.first,dict(self.second,false_text="a different claim")))
        self.assertTrue(self.issue["recommended"])
        self.assertNotIn("opposition_hold",self.issue)

    def test_ungrounded_conflict_is_not_sent_for_confirmation(self):
        self.assertTrue(self.run_check(dict(self.first,quote="No such condition is in the actual manuscript.")))
        self.assertEqual(self.client.complete.call_count,1)

    def test_two_matching_verdicts_with_both_spans(self):
        self.assertFalse(self.run_check(self.first,self.second))
        self.assertEqual(self.issue["opposition_hold"]["quote"],QUOTE)
        self.assertTrue(self.issue["requires_check"])
        self.assertFalse(self.issue["recommended"])
        self.assertEqual(self.coverage["comparison_check"]["held"],1)

    def test_causal_overreach_alone_does_not_remove(self):
        self.assertTrue(self.run_check(dict(self.first,outcome="overreach")))
        self.assertEqual(self.client.complete.call_count,1)

    def test_completed_opposition_avoids_another_request(self):
        self.coverage["opposition"]["records"]=[dict(index=0,outcome="survives")]
        self.assertTrue(self.run_check({}))
        self.client.complete.assert_not_called()

    def test_conflict_pending_unchecked_explicit_decisions_preserved(self):
        from reviewdesk import reports
        self.coverage["opposition"]["records"] = [dict(index=0, outcome="conflict", reason_zh=REASON)]
        data = dict(issues=[self.issue], coverage=self.coverage)
        artifact = dict(kind="review", language="English", data=data)
        def candidates():
            return reports.candidate_review(artifact, dict(annotations=[]))
        self.assertEqual(candidates()["selected"], [])
        self.assertTrue(candidates()["issues"][0]["opposition_conflict"])
        data["decisions"] = {"ai:0": "accepted"}
        self.assertEqual(candidates()["selected"], ["ai:0"])
        data["decisions"] = {}
        data["selected_keys"] = ["ai:0"]
        self.assertEqual(candidates()["selected"], ["ai:0"])

    def test_duplicate_invalid_or_cross_case_verdict(self):
        rr.record(dict(opposition=[None, dict(id="S9",outcome="conflict",reason_zh=REASON),
                       dict(id="S1",outcome=[],reason_zh=REASON)]),{"S1":0},self.coverage)
        self.assertFalse(self.coverage["opposition"]["records"])

    def test_comparison_veto_cites_both_sides(self):
        self.client.complete.side_effect=[
            dict(errors=[dict(id="S1",quote=QUOTE,reason_zh=REASON)],recover=[]),
            dict(false_statements=[dict(id="S1",false_text=ERROR,reason_zh=REASON)])]
        review_design.verify(self.client, [self.issue], [self.issue], {1:QUOTE}, self.coverage)
        self.assertFalse(self.issue["recommended"])
        self.assertEqual(self.issue["opposition_hold"]["page"],1)
        self.assertEqual(self.issue["opposition_hold"]["false_text"], ERROR)

