import unittest
from reviewdesk import research_questions as rq


def issue(n, q=1, **extra):
    row = dict(kind="core", audit_status="keep", severity="major", quote=str(n), verified=True,
               comment_en="Control?", comment_zh="对照？", question_id=q, impact="central",
               priority_check=dict(impact="central", basis="supported", axis="design"))
    row.update(extra)
    return row


class QuestionsTest(unittest.TestCase):
    def setUp(self):
        self.questions = rq.parse([dict(question_zh=f"是否存在混杂因素{i}？", test_zh="对照两组差别",
                                         page=1, axis="design") for i in range(7)], [1])
        self.plan = {"research_questions": self.questions}
        self.c = {}

    def protect(self, rows, active, decision="major_revision"):
        return rq.protect(rows, [{"index": i} for i in range(len(rows))], active,
                          {"recommendation": decision}, self.plan, self.c)

    def test_invalid_pages_ids_duplicates_and_unknown_axes(self):
        self.assertEqual(len(self.questions), 5)
        q = self.questions[0]
        self.assertEqual(rq.parse([q,q,dict(q,page=True),dict(q,page=2),dict(q,axis="bad"),None], [1]), [q])
        row = dict(kind="core")
        self.assertFalse(rq.tag(row, {"question_id":True, "axis":"bad"}, self.questions))
        self.assertEqual(rq.tag(row, {"question_id":2}, self.questions),
                         dict(question_id=2, research_axis="design"))
        self.assertFalse(rq.tag(dict(kind="presentation"), row, self.questions))

    def test_recover_distinct_supported_only(self):
        rows = [issue(0), issue(1), issue(2,2), issue(3,3), issue(4,4)]
        self.assertEqual(self.protect(rows, [0]), [0,2,3])
        self.assertEqual(len(self.c["question_review"]["changes"]), 2)
        self.assertEqual(self.protect(rows, [0], "accept"), [0])
        self.assertEqual(self.protect(rows, [0], "minor_revision"), [0])
        self.assertEqual(self.protect(rows, []), [])

    def test_no_reintroduction_when_blocked(self):
        for change in [dict(contradicted=True), dict(manual_check="check"), dict(ocr_quote=True),
                       dict(priority_check={"basis":"conditional","impact":"central"}), dict(editor_hold=True),
                       dict(selection_check={"action":"covered"}), dict(selection_check={"action":"hold"}),
                       dict(audit_status="duplicate"), dict(requires_check=True), dict(verified=False),
                       dict(quote="0"), dict(comment_en="")]:
            with self.subTest(change=change):
                self.assertEqual(self.protect([issue(0), issue(1,2,**change)], [0]), [0])

    def test_full_list_replaces_only_weak_repeat(self):
        rows = [issue(i) for i in range(7)] + [issue(7,2)]
        active = list(range(7))
        self.assertEqual(self.protect(rows, active), active)
        rows[6].update(impact="local", priority_check={}, severity="minor")
        self.assertEqual(self.protect(rows, active), [0,1,2,3,4,5,7])

    def test_equal_priority_and_gaps_after_guards(self):
        rows = [issue(0), issue(1), issue(2,2), issue(3,3)]
        self.protect(rows, [0,1,2])
        selected = rows[:3]
        for i,row in enumerate(selected):
            row.update(recommended=True, recommendation_rank=i)
        rq.finish(self.plan, rows, selected, self.c)
        self.assertEqual([r["quote"] for r in selected], ["0","2","1"])
        report = self.c["question_review"]
        self.assertFalse(report["changes"][0]["retained"])
        self.assertEqual(report["questions"][2]["reserve"], [3])
        self.assertTrue(rows[3]["question_gap"])
        self.assertEqual(rq.order_omissions([1,3], [0], rows), [3,1])

    def test_axis_survives_without_plan(self):
        rows = [issue(0)]
        rq.finish({}, rows, [], {})
        self.assertEqual(rows[0]["research_axis"], "design")

