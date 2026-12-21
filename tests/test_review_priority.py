"""Offline tests with synthetic titles and evidence only."""
import json
import tempfile
from pathlib import Path
from unittest import TestCase

from reviewdesk import review_priority as p, workflow as w
from reviewdesk.app import Desk, JobRequest


class PriorityTests(TestCase):
    def test_clean_profile_defaults_to_solo_and_preserves_saved_provider(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            desk = Desk(data)
            job = JobRequest(file_id="fixture", mode="review")
            self.assertEqual(job.review_engine, "configured")
            self.assertFalse(job.allow_remote)
            config = w.engine_settings(desk.settings(), job.review_engine)
            self.assertEqual(config["provider"], "deepseek")
            self.assertEqual(config["model"], "deepseek-flash")
            self.assertNotEqual(config.get("review_engine"), "hybrid")
            with self.assertRaises(w.WorkflowError):
                w.ChatClient(config, False)
            desk.save_settings({"provider": "ollama", "model": "offline"})
            saved = Desk(data).settings()
            self.assertEqual(saved["provider"], "ollama")
            self.assertIn("127.0.0.1", saved["base_url"])
            self.assertEqual(saved["api_key_env"], "")
            self.assertEqual(saved["model"], "offline")

    def test_hidden_origin_and_two_rounds_of_numbering(self):
        issues = [dict(kind="core", severity="major", audit_basis="check") for _ in range(6)]
        ev = [dict(index=i, quote=f"quote-{i}", page=i, comment=f"issue-{i}", reviewer="secret")
              for i in (5, 3, 1)]
        coverage = {}

        def call(client, payload, valid, **kw):
            self.assertNotIn("secret", json.dumps(payload))
            self.assertEqual(payload["original_excerpts"], [{"page": 3, "text": "Counterevidence."}])
            rows = [dict(index=e["index"], reason_zh=e["quote"],
                         impact={1:"omit", 3:"local", 5:"central"}[e["page"]])
                    for e in reversed(payload["findings"])]
            self.assertTrue(valid({"ranked": rows}))
            for wrong in (False, -1, 0.0, 100, rows[1]["index"]):
                self.assertFalse(valid({"ranked": [dict(rows[0], index=wrong), *rows[1:]]}))
            return {"ranked": rows}

        shortlist = p.rank(None, call, ev, issues, {}, coverage, lambda _: None, {3:"Counterevidence."})
        self.assertEqual([e["index"] for e in shortlist], [5, 3])
        self.assertEqual(issues[1]["impact"], "omit")
        self.assertEqual(issues[3]["severity"], "minor")
        self.assertEqual(coverage["editorial_selection"], dict(assessed=3, shortlisted=2))
        blind, old = p.anonymize(shortlist)
        for row in blind:
            self.assertEqual(row["page"], old[row["index"]])
        self.assertEqual(old, p.anonymize(list(reversed(shortlist)))[1])
        restored = p.restore(dict(recommended_indices=[True, old.index(5), -1, 99],
                                  contradicted_indices=[old.index(3), 0.5],
                                  final_comments=[dict(index=old.index(5)), dict(index=False)]), old)
        self.assertEqual(restored, dict(recommended_indices=[5], contradicted_indices=[3],
                                        final_comments=[dict(index=5)]))
        self.assertEqual(issues[5]["priority_reason"], "quote-5")

    def test_empty_pool_never_substitutes_rejected_issues(self):
        self.assertEqual(p.rank(None, None, [], [], None, {}, None), [])
        self.assertEqual(p.select_limit([], [], [0]), [])
        self.assertEqual(p.restore({"recommended_indices": [0, True]}, [])["recommended_indices"], [])

    def test_priority_and_limits(self):
        issues = [dict(kind="core", verified=True, priority_order=i, impact="material") for i in range(9)]
        evidence = [dict(index=i) for i in range(8)]
        proposed = [True, 8, 7, 6, 5, 4, 3, 3, 2, 1, 0]
        self.assertEqual(p.select_limit(issues, evidence, proposed), list(range(8)))
        for row in issues:
            row["impact"] = "local"
        self.assertEqual(p.select_limit(issues, evidence, proposed), list(range(5)))
        for row in issues:
            row["impact"] = "central"
        chosen = w._recommend_issues(issues, evidence, p.select_limit(issues, evidence, proposed))
        self.assertEqual(chosen, issues[:7])

    def test_sample_is_bounded_and_separates_page_fragments(self):
        for count in (1, 70):
            source = {n: "首" + "x"*8000 + "末" for n in range(1, count+1)}
            out = p.sampling(source, dict.fromkeys(source, "main"), 5000)
            self.assertEqual(out[0]["page"], 1)
            self.assertTrue(out[0]["text"].startswith("首"))
            self.assertTrue(out[-1]["text"].endswith("末"))
            self.assertEqual(out[-1]["page"], count)
            self.assertLessEqual(sum(len(r["text"].encode()) for r in out), 5000)

    def test_local_titles_have_no_reports(self):
        titles = p.related_titles("Hybrid power plants with surrogate energy management", {})
        self.assertTrue(titles)
        self.assertLessEqual(len(titles), 3)
        self.assertTrue(all(set(t) == {"year", "doi", "title"} for t in titles))
        self.assertEqual(p.related_titles("Lithium battery", {}), [])
        self.assertNotIn(titles[0], p.related_titles(titles[0]["title"], {}))


    def test_nested_quotes_share_a_concern_but_different_conditions_survive(self):
        first = dict(quote="The reference measurement shows a sharp peak", page=1, recommended=True,
                     comment_zh="标定曲线不能排除温度漂移的影响", comment_en="Calibration fails to exclude thermal drift at 10 degrees.")
        second = dict(first, quote="The reference measurement")
        different = dict(second, comment_en=first["comment_en"].replace("10", "50"))
        other_page = dict(first, page=2)
        p.hold_overlaps([first, second, different, other_page])
        self.assertTrue(first["recommended"] and different["recommended"] and other_page["recommended"])
        self.assertFalse(second["recommended"])
        self.assertIn("manual_check", second)

    def test_conflicting_order_is_not_a_recommendation(self):
        for statement, valid in [
            ("活性更低（~85.2% vs ~71.7%）", False),
            ("a higher bias (−20 mV vs. −10 mV)", False),
            ("a higher bias (20 mV vs. 10 mV)", True),
            ("a lower bias (5 V vs 100 mV)", True),
            ("a lower bias (10% vs 20%)", True),
            ("not lower (70% vs 50%)", True),
            ("相差（80% vs 70%）", True),
        ]:
            with self.subTest(statement=statement):
                row = dict(recommended=True, comment_en=statement)
                p.hold_direction_conflicts([row])
                self.assertEqual(row["recommended"], valid)
