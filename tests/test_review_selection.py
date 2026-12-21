"""Synthetic cases for the editorial pass. No model or network required."""
from unittest import TestCase
from unittest.mock import Mock

from reviewdesk import review_selection as editor
from reviewdesk.review_evidence import hold_inconsistent_wording


def question(i):
    return dict(kind="core", severity="major", audit_status="keep", impact="material", verified=True,
                comment_zh="具体问题" + str(i), comment_en="Question " + str(i), page=1, quote="A text fragment.")


class SelectionTests(TestCase):
    def test_bilingual_measurement_guard_respects_rounding_and_examples(self):
        bad = dict(recommended=True,comment_zh="8 V 与 1 V 对照。",comment_en="The control used 1 V.")
        rounded = dict(recommended=True,comment_zh="2.34 V 约为 2.3 V。",comment_en="Measured 2.34 V.")
        example = dict(recommended=True,comment_zh="1 V 之外（如 9 V）。",comment_en="Beyond 1 V.")
        hold_inconsistent_wording([bad,rounded,example],{1:"Controls used 1 V and 2.34 V."})
        self.assertIn("8 V",bad["manual_check"])
        self.assertNotIn("manual_check",rounded)
        self.assertNotIn("manual_check",example)

    def test_claimed_label_mismatch_with_identical_assignments(self):
        first = "Inconsistent groups: 3.8 mA as slow-scan and 7.3 mA as fast-scan, whereas "
        wrong = dict(recommended=True,comment_en=first+"7.3 for fast scan and 3.8 for slow scan.")
        other = dict(recommended=True,comment_en=first+"3.8 for fast scan and 7.3 for slow scan.")
        hold_inconsistent_wording([wrong,other],{})
        self.assertIn("manual_check",wrong)
        self.assertNotIn("manual_check",other)

    def run_case(self, count, output, **changes):
        issues = [question(i) for i in range(count + len(output))]
        for item in issues[count:]:
            item.update(changes)
        model = Mock()
        model.complete.return_value = {"checks": [dict(id="Q"+str(i), action=action, target=target,
                                                       reason_zh="独立对照条件不同。")
                                               for i,(action,target) in enumerate(output, 1)]}
        coverage = {}
        selected = editor.check(model, issues, [dict(index=i) for i in range(len(issues))], list(range(count)),
                                {1:"A text fragment."}, {}, {"recommendation":"major_revision"}, coverage,
                                lambda _: None)
        return selected, issues, coverage, model

    def test_add_uses_original_ids_and_never_more_than_two(self):
        ids, items, coverage, model = self.run_case(4, [("add", None)] * 3)
        self.assertEqual(ids, list(range(6)))
        self.assertEqual(coverage["selection_check"]["before"], [0,1,2,3])
        self.assertEqual(items[5]["comment_en"], "Question 5")
        self.assertFalse(items[6]["selection_check"]["applied"])
        self.assertEqual(model.complete.call_args.args[0]["available_slots"], 3)

    def test_invalid_target_does_not_partially_replace(self):
        for target in [True, 1, "Q1", "S9", [], None]:
            ids, items, coverage, _ = self.run_case(7, [("swap", "S3"), ("covered", target)])
            self.assertEqual(ids, list(range(7)))
            self.assertEqual(coverage["selection_check"]["status"], "invalid")
            self.assertFalse(any("selection_check" in item for item in items))

    def test_protects_critical_and_referenced_items(self):
        ids, _, _, _ = self.run_case(7, [("swap","S1"),("covered","S2"),("swap","S2"),("add",None)])
        self.assertEqual(ids, list(range(7)))
        ids, _, _, _ = self.run_case(7, [("swap","S5"), ("swap","S5")])
        self.assertEqual(ids,[0,1,2,3,7,5,6])
        self.assertEqual(self.run_case(7,[("swap","S6")],severity="minor")[0],list(range(7)))

    def test_partial_keeps_unanswered_items_out(self):
        model = Mock()
        model.complete.return_value = dict(checks=[dict(id="Q2",action="add",reason_zh="独立问题")])
        items = [question(i) for i in range(4)]
        coverage = {}
        result = editor.check(model,items,[dict(index=i) for i in range(4)],[0],{1:"A text fragment."},
                              {},{"recommendation":"major_revision"},coverage,lambda _:None)
        self.assertEqual(result,[0,2])
        self.assertEqual(coverage["selection_check"]["status"],"partial")

    def test_unreviewed_or_weak_candidates_are_never_sent(self):
        for values in [dict(manual_check="hold"),dict(contradicted=True),dict(verified=False),dict(ocr_quote=True),
                       dict(audit_status="refuted"),dict(impact="omit"),dict(kind="presentation"),
                       dict(comment_zh=""),dict(audit_status="uncertain")]:
            ids, _, coverage, model = self.run_case(3,[("add",None)],**values)
            self.assertEqual(ids,[0,1,2])
            self.assertNotIn("selection_check",coverage)
            model.complete.assert_not_called()

