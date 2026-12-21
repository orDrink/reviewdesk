"""Priority checking must be conservative with units, evidence and unsupported allegations."""
import unittest
from unittest.mock import Mock

from reviewdesk import review_iteration as it


class CalculationTests(unittest.TestCase):
    def setUp(self):
        self.a = "The second batch delivered 2.5 Ah in the validation experiment."
        self.b = "The initial sample capacity was 2.0 Ah under constant load."
        self.source = {1: self.a, 3: self.b}
        self.row = dict(index=0, op="gain", assumption_zh="电流及温度一致。",
                        a=dict(page=1, value="2.5", unit="Ah", quote=self.a),
                        b=dict(page=3, value="2.0", unit="Ah", quote=self.b))

    def test_estimate_and_reverse_anonymous_index(self):
        result = it.steps([self.row], [9, 6], self.source)
        self.assertEqual(list(result), [9])
        self.assertEqual(float(result[9]["result"]), 25)
        for op, answer in (("ratio", 1.25), ("product", 5), ("quotient", 1.25), ("difference", .5)):
            self.assertEqual(float(it.calculate(dict(self.row, op=op), self.source)["result"]), answer)

    def test_invalid_input(self):
        for key, value in (("page", True), ("page", 2), ("unit", "A"), ("value", "2"),
                           ("value", "3-0.5"), ("quote", self.b), ("unit", ["Ah"])):
            self.assertIsNone(it.calculate(dict(self.row, a=dict(self.row["a"], **{key: value})), self.source))
        for op in (None, "eval", ["product"]):
            self.assertIsNone(it.calculate(dict(self.row, op=op), self.source))
        self.assertFalse(it.steps([dict(self.row, index=True)], [10], self.source))

    def test_duplicates_ocr_and_truncation(self):
        for page in (self.a * 2, "[Page OCR, low confidence] " + self.a):
            self.assertIsNone(it.calculate(self.row, {1: page, 3: self.b}))
        self.row["a"]["quote"] = self.a.split(" in the")[0]
        self.assertIsNone(it.calculate(self.row, {1: self.a.replace("Ah ", "Ah/g "), 3: self.b}))

    def test_zero_and_unit_mismatch(self):
        for replacement, value, unit in (("0 Ah", "0", "Ah"), ("2.0 mAh", "2.0", "mAh")):
            phrase = self.b.replace("2.0 Ah", replacement)
            self.row["b"].update(quote=phrase, value=value, unit=unit)
            self.assertIsNone(it.calculate(self.row, {1: self.a, 3: phrase}))

    def test_percentage_points(self):
        text = "The cell efficiency changed from 85% to 93% under load."
        result = it._local_difference(dict(page=1, quote=text), {1: text})
        self.assertEqual((result["result"], result["unit"]), ("8", "百分点"))

    def test_physics_with_mass_area_and_energy(self):
        c = {"priority_review": {"estimates": []}}
        it.add_physical_checks({1: "The discharge delivered 3.2 Ah at a mean voltage of 3.6 V.",
                                2: "Values were 5 mAh g− 1 and 15 Wh kg-1 under load.",
                                3: "Constant current at 2 mA/cm² for a capacity of 3 mAh cm−2."}, c)
        self.assertEqual([(float(x["result"]), x["unit"]) for x in c["priority_review"]["estimates"]],
                         [(11.52, "Wh"), (3, "V"), (1.5, "h")])

    def test_no_mixed_dimensions_boundaries_or_ocr(self):
        c = {"priority_review": {"estimates": []}}
        it.add_physical_checks({1: "The discharge delivered 3.2 Ah/kg at a mean voltage of 3.6 V.",
                                2: "Values were 5 mAh g− 1. A separate cell delivered 15 Wh kg-1.",
                                3: "[Page OCR, scan] The results were 1 Ah at 3 V.",
                                4: "Capacity (2 Ah for cell A and 4 Ah for cell B), voltage (3 V for cell A)."}, c)
        self.assertFalse(c["priority_review"]["estimates"])


class RecheckTests(unittest.TestCase):
    def setUp(self):
        self.source = {1: "Only the first test used a matched control cell.",
                       2: "The second test included three independent batches."}
        self.issues = [dict(verified=True, kind="core", audit_status="keep", page=n,
                            quote=t, impact="material", comment=t, priority_order=n-1)
                       for n, t in self.source.items()]
        self.evidence = [dict(index=n) for n in (0, 1)]
        self.coverage = {}
        self.rows = [dict(id=f"F{n}", basis="supported", impact="central", page=n,
                          quote=t, axis="design", reason_zh="对照组决定因果解释。") for n, t in self.source.items()]

    def run_check(self):
        client = Mock()
        client.complete.return_value = dict(checks=self.rows)
        return it.revisit(client, self.evidence, self.issues, {}, self.source, self.coverage, {}, Mock())

    def test_disagreement_holds_without_erasing(self):
        self.rows[0]["basis"] = "conflict"
        remaining = self.run_check()
        self.assertEqual([e["index"] for e in remaining], [1])
        self.assertTrue(self.issues[0]["requires_check"])
        self.assertEqual(self.issues[0]["audit_status"], "uncertain")
        self.assertEqual(self.coverage["priority_review"]["held"], 1)

    def test_invalid_cross_reference_does_not_hold(self):
        self.rows[0].update(basis="conflict", page=2, quote=self.source[2])
        self.assertEqual(len(self.run_check()), 2)
        self.assertNotIn("priority_check", self.issues[0])
        self.assertEqual(self.coverage["priority_review"]["status"], "partial")

    def test_duplicate_keys_and_no_eligible_pair(self):
        self.rows[1] = dict(self.rows[0])
        self.assertIs(self.run_check(), self.evidence)
        self.issues[1]["ocr_quote"] = True
        self.coverage.clear()
        self.assertIs(self.run_check(), self.evidence)
        self.assertFalse(self.coverage)

    def test_reorder_including_last_minute_additions(self):
        self.rows[0]["basis"] = "conditional"
        self.assertEqual(self.run_check()[0]["index"], 1)
        selected = [dict(x, recommendation_rank=n) for n, x in enumerate(self.issues)]
        it.prioritize_selected(selected, self.coverage)
        self.assertEqual([x["page"] for x in selected], [2, 1])
        self.assertEqual([x["recommendation_rank"] for x in selected], [0, 1])
        self.assertEqual(self.coverage["priority_review"]["reordered"], 2)

