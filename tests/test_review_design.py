"""Synthetic paired comparison tests. No stored manuscripts or network calls."""
from unittest import TestCase
from unittest.mock import Mock, patch

from reviewdesk import review_design as design, workflow as w

A = "The control samples were measured on a different day."
B = "The authors attribute the observed change to the coating."
SOURCE = {1: A, 2: B}
BLOCK = [dict(page=k, text=v) for k, v in SOURCE.items()]
CONFIG = dict(provider="deepseek", model="deepseek-flash", api_key="fixture")


def comparison(**kw):
    row = dict(page=1, quote=A, support_page=2, support_quote=B, status="open",
               comparison_zh="对照组另一天测量", rival_zh="日间漂移", test_zh="同日交叉测试",
               boundary_zh="无法区分日期与涂层效应", comment_en="Dates may confound the effect.",
               comment_zh="日期不同，涂层效应可能混杂了日间漂移。", severity="major")
    return {**row, **kw}


def evaluate(*rows, source=SOURCE):
    return design.evaluate({"comparisons": list(rows)}, BLOCK,
                           {n: w._normalize_quote(t) for n, t in source.items()},
                           "English", w._anchor_issues, w._normalize_quote)


class DesignTests(TestCase):
    def test_review_error_needs_two_checks_and_precise_words(self):
        first = dict(errors=[dict(id="S1", reason_zh="意见和原文的组别顺序相反。", quote=A)], recover=[])
        for span, hold in [("invented statement", False), ("confound the effect", True)]:
            client = Mock()
            client.complete.side_effect = [first, dict(false_statements=[
                dict(id="S1", false_text=span, reason_zh="意见中对两组测量日期的描述颠倒了。")])]
            _, items = evaluate(comparison())
            items[0].update(recommended=True, recommendation_rank=0)
            state = {}
            design.verify(client, items, items[:], SOURCE, state)
            self.assertEqual(items[0]["recommended"], not hold)
            self.assertEqual(state["comparison_check"]["held"], int(hold))
            self.assertNotIn("errors", client.complete.call_args.args[0])

    def test_recover_only_audited_material_in_a_free_slot(self):
        for count in (6, 7):
            chosen = [evaluate(comparison())[1][0] for _ in range(count)]
            for idx, item in enumerate(chosen):
                item.update(recommended=True, recommendation_rank=idx)
            _, pool = evaluate(comparison())
            pool[0].update(impact="central", audit_status="narrow")
            reject = {**pool[0], "audit_status": "refuted"}
            proven = dict(id="R1", quote=A, reason_zh="两组的采样时刻不同会影响解释。")
            client = Mock()
            client.complete.return_value = dict(errors=[], recover=[proven, proven, {**proven, "id": "R2"}])
            design.verify(client, chosen+[reject]+pool, chosen, SOURCE, {})
            self.assertEqual(len(chosen), 7)
            self.assertEqual(pool[0]["recommended"], count == 6)
            self.assertFalse(reject["recommended"])

    def test_basis_check_needs_specific_overlap_and_evidence(self):
        source = {4: "Values of 120 and 150 W/kg are based on the total mass of all components."}
        example = {"comment_en": "At this load it gives 150 and 200 W/kg with the housing excluded."}
        self.assertIn("150 W/kg", design.basis_warning(example, source))
        self.assertFalse(design.basis_warning(example, {}))
        self.assertFalse(design.basis_warning({"comment_en": "150 and 200 W/kg with and without housing."}, source))
        self.assertFalse(design.basis_warning({"comment_en": "150 and 200 J/kg excluding housing."}, source))

    def test_balance_check_requires_numeric_composition_and_declared_valence(self):
        item = {"comment_zh": "若Ti4+保持不变，K₂TiBr₃Cl₃电荷不平衡。", "kind": "core",
                "recommended": True, "recommendation_rank": 0}
        self.assertIn("2+4-3-3 = 0", design.balance_warning(item))
        for text in ("K2TiBr3Cl3电荷不平衡", "Ti4+ 对应 K2TiBr3Cl2电荷不平衡",
                     "Ti4+ 和 Ti3+ 共存，K2TiBr3Cl3电荷不平衡", "Ti4+ 对应 K2TiBr3Cl3"):
            self.assertFalse(design.balance_warning(dict(comment_zh=text)))
        state = {}
        self.assertFalse(design.check_balance([item], state))
        self.assertNotIn("recommendation_rank", item)
        self.assertEqual(state["balance_holds"], 1)
        reply = w.review_stages.guard_decision({"recommendation": "reject"}, [], state)
        self.assertEqual(reply["recommendation"], "undecided")

    def test_open_pair_can_only_be_a_candidate(self):
        checks, items = evaluate(comparison(recommended=True, audit_status="keep"), comparison())
        self.assertEqual(len(checks), 1)
        self.assertEqual([a["page"] for a in checks[0]["anchors"]], [1, 2])
        self.assertEqual(items[0]["review_pass"], "design")
        self.assertFalse(items[0]["recommended"])
        self.assertNotIn("audit_status", items[0])
        self.assertEqual(w._review_evidence(items, expanded=True)[0]["linked_sources"][0]["quote"], B)

    def test_resolved_or_unclear_is_never_a_criticism(self):
        for status in ("resolved", "unclear"):
            cards, issues = evaluate(comparison(status=status, comment_en=None))
            self.assertEqual(len(cards), 1)
            self.assertFalse(issues)

    def test_both_spans_must_be_distinct_unique_present_non_ocr(self):
        for entry in [comparison(support_quote=A, support_page=1), comparison(page=True),
                      comparison(support_page=1), comparison(support_quote="invented passage"),
                      comparison(status="keep"), comparison(test_zh=17), comparison(comment_zh={}), None]:
            self.assertEqual(evaluate(entry), ([], []))
        for source in ({1: A, 2: B+B}, {1: "[page ocr, unverified] "+A, 2: B},
                       {1: A, 2: "[page ocr, unverified] "+B}):
            self.assertEqual(evaluate(comparison(), source=source), ([], []))

    def test_sampling_retains_real_windows_and_contrast_within_budget(self):
        source = {1: "水" * 5000, 2: A+B, 3: "Filler " * 900}
        subset = design.sample(source, {n: "main" for n in source}, 3200)
        self.assertLessEqual(sum(len(p["text"].encode())+96 for p in subset), 3200)
        self.assertIn(2, {p["page"] for p in subset})
        self.assertTrue(all(p["text"] in source[p["page"]] for p in subset))
        self.assertFalse(design.applicable({"article_type": "review"}, source))
        self.assertTrue(design.applicable({"article_type": "experiment"}, source))

    def test_workflow_isolated_reader_and_nonfatal_failure(self):
        for ok in (True, False):
            calls = []
            def respond(client, payload, **kw):
                task = payload["task"]
                calls.append(task)
                if task == "study_map":
                    return dict(objective="sensor", main_claim="accuracy", article_type="experiment")
                if task == "design_comparisons":
                    self.assertNotIn("study", payload)
                    self.assertFalse(client.review_images)
                    if not ok:
                        raise w.WorkflowError("unavailable")
                    return dict(comparisons=[comparison(status="resolved")])
                if task == "review_block":
                    return dict(synopsis="Observation", issues=[])
                if task == "synthesize_review":
                    return dict(summary_zh="实验。", summary_en="Study.", recommended_indices=[],
                                recommendation="minor_revision")
                self.fail(task)
            with patch.object(w.ChatClient, "complete", autospec=True, side_effect=respond):
                x = w.run_workflow(mode="review", pages=BLOCK, settings=CONFIG, allow_remote=True,
                                   review_depth="standard")
            self.assertEqual(calls.count("design_comparisons"), 1)
            state = x["coverage"]["design_review"]
            self.assertEqual(state["status"], "completed" if ok else "model_failed")
            self.assertEqual(len(state["checks"]), int(ok))
            self.assertEqual(x["issues"], [])

    def test_synthesis_retries_format_without_rereading_paper(self):
        client = w.ChatClient(CONFIG, True)
        payload = {"task": "synthesize_review", "evidence": [{"index": 4}]}
        good = {"recommended_indices": [4]}
        with patch.object(client, "complete", side_effect=[{}, w.ModelReplyError("invalid"), good]) as call:
            self.assertEqual(w._structured(client, payload, lambda r: bool(r)), good)
        self.assertEqual(call.call_count, 3)
        self.assertEqual(call.call_args.args[0]["evidence"], payload["evidence"])
        self.assertIn("recommended_indices", call.call_args.args[0]["retry"])
        with patch.object(client, "complete", side_effect=w.WorkflowError("transport")) as call:
            with self.assertRaises(w.WorkflowError):
                w._structured(client, payload, bool)
            self.assertEqual(call.call_count, 1)

    def test_missing_fields_recover_with_one_split_only(self):
        client = w.ChatClient(CONFIG, True)
        good = dict(synopsis="Valid.", issues=[])
        with patch.object(client, "complete", side_effect=[{}, {}, good, good]) as call:
            result = w._review_block(client, BLOCK, "English", {})
        self.assertIn("synopsis", call.call_args_list[1].args[0]["retry"])
        self.assertEqual(len(result[0]), 2)
        with patch.object(client, "complete", return_value={}) as call:
            with self.assertRaises(w.ModelReplyError):
                w._review_block(client, BLOCK*4, "English", {})
            self.assertEqual(call.call_count, 4)

