"""External reviews must not introduce unverified PDF highlights."""

from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pymupdf

from reviewdesk.external_location import locate
from reviewdesk.storage import Storage


UNIQUE = "Values were recorded at 20 mA for 5 minutes."
REPEATED = "Repeated phrase on two pages."
SAME = "Twice on one page."


class ExternalLocationTests(unittest.TestCase):
    def setUp(self):
        self.library = Storage(self.enterContext(TemporaryDirectory()))
        with pymupdf.open() as pdf:
            first = pdf.new_page()
            first.insert_text((56, 80), REPEATED)
            first.insert_text((56, 110), SAME)
            first.insert_text((56, 140), SAME)
            first.insert_text((56, 170), "Group 1 received -20.5 mA.")
            second = pdf.new_page()
            second.insert_text((60, 75), UNIQUE)
            second.insert_text((60, 100), REPEATED)
            second.insert_text((60, 130), "The electrolyte was charac-\nterized at 30 degrees.")
            second.set_rotation(90)
            third = pdf.new_page()
            third.insert_text((60, 90), "在本次试验中，使用了五个\n独立样本进行测定。", fontname="china-s")
            paper = self.library.create_manuscript({"title": "Test paper"}, [("sample.pdf", pdf.tobytes())])
        self.file = paper["files"][0]["id"]

    def check(self, *issues):
        return locate(self.library, self.file, list(issues))

    def test_reported_page_and_rotation(self):
        item = dict(page=2, quote=UNIQUE, rects=[[0, 0, 1, 1]], comment_en="Check load.")
        row, wrapped = self.check(item, dict(page=2, quote="The electrolyte was characterized at 30 degrees."))
        self.assertEqual(row["location_status"], "exact")
        self.assertEqual(row["comment_en"], item["comment_en"])
        self.assertTrue(row["verified"] and row["pdf_located"])
        self.assertEqual(item["rects"], [[0, 0, 1, 1]])
        self.assertEqual(len(row["rects"]), 1)
        x0, y0, x1, y1 = row["rects"][0]
        self.assertTrue(.85 < x0 < x1 < 1 and 0 < y0 < y1 < .7)
        self.assertEqual(len(wrapped["rects"]), 2)
        self.assertTrue(wrapped["pdf_located"])

    def test_relocate_and_recover_missing_page(self):
        bad, absent, outside = self.check(*(dict(page=n, quote=UNIQUE) for n in [1, None, 7]))
        self.assertEqual([r["reported_page"] for r in (bad, absent, outside)], [1, None, 7])
        for row in (bad, absent, outside):
            self.assertEqual(row["location_status"], "relocated")
            self.assertTrue(row["verified"] and row["pdf_located"])
            self.assertEqual(row["page"], 2)
        chinese, = self.check(dict(quote="使用了五个独立样本进行"))
        self.assertEqual(chinese["page"], 3)
        self.assertEqual(len(chinese["rects"]), 2)

    def test_ambiguous_and_page_only_are_unverified(self):
        rows = self.check(dict(page=3, quote=REPEATED), dict(page=1, quote=SAME), dict(page=None, quote=SAME),
                          dict(page=2, quote=""), dict(page=90, quote=""), dict(quote=""),
                          dict(page=1, quote="Figure 1", verified=True, pdf_located=True, rects=[[0,0,1,1]]))
        self.assertEqual([i["location_status"] for i in rows], ["ambiguous"] * 3 + ["page_only"] + ["unmatched"] * 3)
        self.assertEqual([i["page"] for i in rows], [3, 1, None, 2, None, None, 1])
        for row in rows:
            self.assertFalse(row["verified"] or row["pdf_located"] or row["rects"])
            self.assertTrue(row["manual_check"])

    def test_missing_pdf_and_partial_scan_never_claim_a_match(self):
        row, = locate(self.library, None, [dict(page=2, quote=UNIQUE)])
        self.assertIsNone(row["page"])
        self.assertEqual(row["location_status"], "no_pdf")
        self.assertFalse(row["verified"])
        with patch("reviewdesk.external_location.MAX_TEXT_CHARS", 170):
            row, exact = self.check(dict(quote=UNIQUE), dict(page=2, quote=UNIQUE))
        self.assertFalse(row["verified"] or row["rects"])
        self.assertEqual(row["location_status"], "unmatched")
        self.assertTrue(exact["verified"])

    def test_no_partial_numeric_or_unit_matches(self):
        for row in self.check(*(dict(quote=phrase) for phrase in [
            UNIQUE.replace("20 mA", "20 MA"), "20.5 mA.", "Group 1 received -20", "0.5 mA.",
            UNIQUE.replace("20", "22"), "Group 1 received 20.5 mA.",
        ])):
            self.assertFalse(row["verified"] or row["rects"], row)
