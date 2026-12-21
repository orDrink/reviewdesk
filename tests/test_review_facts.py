"""Synthetic evidence tracing and consent boundaries."""
import json
from unittest import TestCase
from unittest.mock import patch

from reviewdesk import review_facts as facts, workflow as w


class ScientificEvidenceTests(TestCase):
    def setUp(self):
        self.source = {n: f"Figure {n}. Results for samples at {n} °C and 1 mA." for n in range(1, 10)}
        self.issues = [dict(page=n, figure_pages=[n]) for n in self.source]
        self.refs = [dict(index=n-1, page=n, quote=t, comment="Which group in this panel?",
                          kind="core", severity="major") for n, t in self.source.items()]
        self.images = {n: bytes([n]) for n in self.source}
        self.valid = dict(index=0, slot=0, sample_zh="样品一", observed_zh="电流稳定",
                          condition="1 °C", hypothesis_zh="低温稳定", relation="limited",
                          limit_zh="只给出一个温度", detail_zh="图1 纵坐标电流")
        self.coverage = {}

    def packet(self, enabled=True):
        return facts.packet(self.refs, self.issues, self.source, self.images if enabled else {})

    def record(self, packet, *rows):
        facts.apply(packet, dict(rows=list(rows)), self.refs, self.issues, self.coverage)
        return self.coverage["fact_review"]["items"]

    def test_bounds_and_referenced_figures(self):
        request = self.packet()
        self.assertEqual(len(request["cases"]), 6)
        self.assertEqual(request["image_pages"], [1, 2, 3, 4])
        self.assertNotIn("image_page", request["cases"][4])

    def test_image_bytes_sent_only_for_approved_subset(self):
        config = dict(provider="deepseek", model="deepseek-flash", api_key="fixture")
        client = w.ChatClient(config, True)
        client.review_images = self.images
        raw = json.dumps({"choices": [{"message": {"content": '{"rows":[]}'}}]}).encode()
        with patch.object(client, "_post", return_value=raw) as post:
            client.complete(self.packet())
            parts = post.call_args.args[0]["messages"][1]["content"]
            self.assertEqual(sum(p["type"] == "image_url" for p in parts), 4)
            client.complete(self.packet(False))
            self.assertIsInstance(post.call_args.args[0]["messages"][1]["content"], str)

    def test_no_images_no_visual_claim(self):
        packet = self.packet(False)
        self.assertFalse(packet["image_pages"])
        card, = self.record(packet, self.valid)
        self.assertNotIn("detail_zh", card)
        self.assertNotIn("image_page", card)
        self.assertEqual(card["condition"], "1 °C")

    def test_cross_sample_condition_and_page_not_accepted(self):
        card, = self.record(self.packet(), dict(self.valid, condition="2 °C", image_page=888))
        self.assertEqual(card["image_page"], 1)
        self.assertEqual(card["condition"], "")
        self.assertEqual(self.coverage["fact_review"]["unmatched_conditions"], 1)

    def test_rejects_unknown_or_duplicated_slots(self):
        cards = self.record(self.packet(), None, dict(self.valid, index=True), dict(self.valid, index=8),
                            dict(self.valid, slot=-1), dict(self.valid, slot=False),
                            dict(self.valid, relation="confirmed"), self.valid, self.valid)
        self.assertEqual(len(cards), 1)
        self.assertEqual(self.refs[0]["experiment"], cards[0])
        self.assertNotIn("audit_status", self.issues[0])

    def test_linked_source_is_local_and_navigation_only_excluded(self):
        self.refs[0]["linked_sources"] = [
            dict(kind="figure", page=3, quote=self.source[3], navigation_only=True),
            dict(kind="support", page=8, quote=self.source[8])]
        packet = self.packet(False)
        self.assertEqual([r["page"] for r in packet["cases"][0]["passages"]], [1, 8])
        card, = self.record(packet, dict(self.valid, slot=1, condition="8 °C"))
        self.assertEqual(card["page"], 8)
        self.assertIn(card["condition"], card["quote"])

    def test_malformed_rows_leave_counts(self):
        facts.apply(self.packet(), {"rows": "irrelevant"}, self.refs, self.issues, self.coverage)
        self.assertEqual(self.coverage["fact_review"]["items"], [])
        self.assertEqual(self.coverage["fact_review"]["requested"], 6)

    def test_unverifiable_anchors_do_not_enter_packet(self):
        self.refs = [dict(self.refs[0], quote="No such result"), dict(self.refs[1], kind="presentation")]
        self.assertFalse(self.packet()["cases"])

    def test_wrong_chart_label_is_hidden_and_flagged(self):
        cards = self.record(self.packet(), dict(self.valid, detail_zh="图2的曲线"))
        facts.check_labels(self.source, self.issues, self.coverage)
        self.assertEqual(self.issues[0]["check_figure_page"], 1)
        self.assertNotIn("detail_zh", cards[0])
        self.assertEqual(self.coverage["fact_review"]["unconfirmed_images"], 1)

    def test_chart_number_on_same_page(self):
        cards = self.record(self.packet(), self.valid)
        facts.check_labels(self.source, self.issues, self.coverage)
        self.assertIn("detail_zh", cards[0])
        self.assertNotIn("check_figure_page", self.issues[0])

