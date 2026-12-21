from unittest import TestCase
from unittest.mock import Mock
from reviewdesk import review_design, review_trace as trace, review_metrics as metrics


class TraceTests(TestCase):
    def setUp(self):
        self.a = dict(kind="core", page=1, quote="The initial device was tested.", verified=True,
                      impact="central", severity="major", audit_status="keep", recommended=True,
                      comment_zh="校准样本与验证样本是否独立？", comment_en="Are calibration and test sets independent?")
        self.b = dict(self.a, page=2, quote="The same sensors were reused.", recommended=False,
                      comment_zh="按设备分组后误差是否仍然下降？", comment_en="Does the error decrease after grouping by device?")
        self.rows = [self.a, self.b]
        self.audit = dict(status="pending", records=[], examined=1, decision="major_revision", indices=[1])
        self.c = dict(reverse_check=self.audit)
        self.ids = {"S1":self.a, "R1":self.b}
        self.pair = dict(id="R1", target="S1", relation="attach",
                         test="after grouping by device", reason_zh="相同误差结论还需分设备验证。")

    def run_trace(self, data=None, invalid=()):
        trace.apply(data if data is not None else [self.pair], self.ids, self.rows, self.c, invalid)
        trace.finish(self.rows, [self.a], self.c)

    def test_attach_from_verified_source_in_both_languages(self):
        self.run_trace()
        self.assertEqual(self.audit["attached"],1)
        self.assertEqual(self.b["included_in"],0)
        self.assertEqual(self.a["linked_sources"][0]["page"],2)
        for k in ("comment_zh","comment_en"):
            self.assertTrue(self.a[k].endswith(self.b[k]))
        self.assertNotIn(self.pair["reason_zh"],self.a["comment_zh"])
        self.assertFalse(self.b["recommended"])

    def test_invalid_or_duplicate_reference_cannot_modify(self):
        self.run_trace([self.pair,self.pair])
        self.assertNotIn("trace_source",self.a)
        self.assertTrue(self.b["test_unchecked"])

    def test_fabricated_condition_is_rejected(self):
        self.run_trace([dict(self.pair,test="after grouping by age")])
        self.assertEqual(self.audit["status"],"partial")
        self.assertEqual(self.audit["unchecked"],[1])

    def test_nonexistent_selected_span_not_covered(self):
        self.run_trace([dict(self.pair, relation="present", proof="testing matched samples")])
        self.assertEqual(self.audit["records"],[])

    def test_target_veto_must_override_coverage(self):
        self.run_trace([dict(self.pair, relation="present", proof="calibration and test sets")])
        self.assertEqual(self.audit["records"][0]["result"],"present")
        trace.finish(self.rows, [], self.c)
        self.assertTrue(self.b["test_gap"])

    def test_preserve_parent_if_uncertain_or_too_long(self):
        self.b["comment_zh"] *= 20
        self.run_trace()
        self.assertEqual(self.audit["gaps"],1)
        self.assertNotIn("trace_original",self.a)

    def test_suspect_or_unsupported_is_not_appended(self):
        self.run_trace(invalid={"S1"})
        self.assertNotIn("trace_source",self.a)
        for field in ("ocr_quote","requires_check","editor_hold","manual_check","contradicted","public_comparison"):
            self.assertFalse(trace.eligible(dict(self.b, **{field:True})))

    def test_verifier_uses_existing_call_and_reconciles(self):
        client = Mock()
        client.complete.return_value = dict(errors=[],recover=[],traces=[self.pair])
        review_design.verify(client, self.rows, [self.a], {1:self.a["quote"],2:self.b["quote"]}, self.c)
        self.assertEqual(client.complete.call_count,1)
        trace.finish(self.rows,[self.a],self.c)
        self.assertEqual(self.audit["attached"],1)

    def test_no_recovery_under_accept(self):
        self.audit["decision"]="accept"
        client=Mock()
        client.complete.return_value=dict(errors=[],recover=[],traces=[self.pair])
        review_design.verify(client,self.rows,[self.a],{},self.c)
        self.assertNotIn("trace_source",self.a)


class EvaluationTests(TestCase):
    def test_importance_kept_when_evidence_fails(self):
        q=dict(C=2,I=2,p=2,evidence="measured in three independent cells")
        self.assertEqual(metrics.quality(q,{1:q["evidence"]}),dict(correctness=1,importance=2,anchored=False))
        self.assertEqual(metrics.quality(q,{2:q["evidence"]})["correctness"],2)
        self.assertFalse(metrics.grounded("The rate was -25 mA per device", "The rate was 25 mA per device"))

    def test_conflict_needs_exact_span_and_two_conditions(self):
        text=dict(en="the control was tested at the same temperature")
        pair=metrics.matches(dict(D=[2]),dict(P=[2]),[2])[2]
        self.assertEqual(pair["strict"],"P")
        row=dict(grade="D",why="条件一致",same_condition=True,same_challenge=True,span="tested at the same temperature")
        self.assertEqual(metrics.resolve(pair,text,row),"D")
        self.assertEqual(metrics.resolve(pair,text,dict(row,same_condition=False)),"P")
        self.assertEqual(metrics.resolve(pair,text,dict(row,span="not in the actual comment")),"P")
        self.assertEqual(metrics.resolve(metrics.matches(dict(P=[2]),{},[2])[2],text,row),"-")

