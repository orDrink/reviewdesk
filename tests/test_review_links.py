"""Synthetic fixtures for inference links and safe PDF navigation."""
from unittest import TestCase
from unittest.mock import Mock

import pymupdf as fitz

from reviewdesk import review_links as links, workflow as w, storage

LEFT = "The calibration was fitted using the identical set of devices"
RIGHT = "and error was estimated by randomly splitting the measurements."
HEAD = "https://doi.org/10.0000/example\nPreprint. Discussion started 2025\n\n"


def locate(source, page=1, quote=LEFT, **extra):
    block = [dict(page=n, text=t) for n,t in source.items()]
    norm = {n:w._normalize_quote(t) for n,t in source.items()}
    item = dict(page=page, quote=quote, comment_en="Check the inference.", **extra)
    return w._anchor_issues([item],block,norm,"English",recover_page=True)[0]


class SourceLinkTests(TestCase):
    def test_outline_retries_only_truncation_with_a_smaller_plan(self):
        client = Mock()
        response = {"objective": "目标", "main_claim": "主张"}
        client.complete.side_effect = [w.ModelOutputLimit("limit"), response]
        payload = {"task": "study_map", "source": [LEFT], "instruction": "long plan"}
        self.assertEqual(w._outline_structured(client, payload, bool, max_tokens=1550), response)
        self.assertTrue(client.outline_shortened)
        retry = client.complete.call_args.args[0]
        self.assertEqual(retry["source"], [LEFT])
        self.assertIn("three short questions", retry["instruction"])
        client.complete.side_effect = w.WorkflowError("offline")
        with self.assertRaisesRegex(w.WorkflowError, "offline"):
            w._outline_structured(client, payload, bool, max_tokens=1550)
        self.assertEqual(client.complete.call_count, 3)

    def test_physical_boundary_and_repeated_masthead(self):
        for head in ("", HEAD):
            src = {1:head+LEFT+("\n\n1" if head else ""),2:head+RIGHT}
            issue = locate(src,2,LEFT+" "+RIGHT)
            self.assertTrue(issue["verified"])
            self.assertEqual((issue["page"], issue["reported_page"]), (1,2))
            self.assertEqual(issue["linked_sources"][0]["quote"], RIGHT.lower())
            self.assertEqual(issue["anchor_repair"], "boundary")
            self.assertIn("unmatched_quote",issue)

    def test_cannot_bridge_gap_or_ocr(self):
        for a,b,n in [(LEFT,RIGHT,3),(LEFT,"Extra evidence "+RIGHT,2),
                      (LEFT+" [page ocr, unverified]",RIGHT,2),(LEFT,RIGHT+" "+RIGHT,2)]:
            self.assertFalse(locate({1:a,n:b},1,LEFT+" "+RIGHT)["verified"])

    def test_line_numbers_must_be_confirmed(self):
        raw = "105  text\nThe instrument used the previously reported\n110  calibration coefficients.\n115  text"
        quote = "The instrument used the previously reported calibration coefficients."
        self.assertEqual(locate({1:raw},1,quote)["anchor_repair"],"margin")
        self.assertFalse(locate({1:raw.split("115")[0]},1,quote)["verified"])

    def test_typography_does_not_change_sign_magnitude_or_subscript(self):
        src = {1:"The measured conductivity varied by −1.45 at γ_{b1} for each run"}
        alt = src[1].replace("−","-").replace("_{b1}","_b1")
        self.assertEqual(locate(src,1,alt)["anchor_repair"],"typography")
        for other in (alt.replace("-1","+1"),alt.replace("45","54"),alt.replace("_","^")):
            self.assertFalse(locate(src,1,other)["verified"])

    def test_only_unique_support_in_supplied_excerpt(self):
        for page in [False, 1, 99, "2"]:
            self.assertNotIn("linked_sources",locate({1:LEFT,2:RIGHT},support_page=page,support_quote=RIGHT))
        item = locate({1:LEFT,2:RIGHT},support_page=2,support_quote=RIGHT)
        self.assertEqual(item["linked_sources"][0]["page"],2)
        for page in [RIGHT+" "+RIGHT,"[page OCR, unverified] "+RIGHT]:
            self.assertNotIn("linked_sources",locate({1:LEFT,2:page},support_page=2,support_quote=RIGHT))

    def test_object_types_and_duplicate_caption(self):
        src = {1:LEFT,2:"Fig. 2 - Error bars\nTable 3. Input data",3:"X = A + B  (7)"}
        item = locate(src)
        item["comment_en"]="Check Fig. 2, Table 3 and Eq. (7)."
        coverage = {}
        links.attach(src,[item],coverage)
        self.assertEqual([(t["kind"],t["page"]) for t in item["linked_sources"]],
                         [("figure",2),("table",2),("equation",3)])
        self.assertEqual(coverage["cross_page_issues"],1)
        self.assertNotIn(("figure","2"),links.index_objects({**src,4:"Figure 2. A duplicate"}))
        self.assertFalse(links.index_objects({2:"Figure 3 shows a difference.\nAuthor (2020)\n[Page OCR, unverified]\nTable 3. Data"}))

    def test_typeset_caption_and_fragmented_formula_are_navigation_only(self):
        src = {1: LEFT, 2: "Fig. 3 | Results for the control.\nTable 4 | Parameters",
               3: "= ∑\nmin  F  (  t  ) / 24  (20)"}
        item = locate(src)
        item["comment_en"] = "Compare Fig. 3 with Table 4 using Eq. (20)."
        links.attach(src, [item], {})
        self.assertNotIn("linked_sources", item)
        for _ in range(2):
            links.attach(src, [item], {}, display=True)
        self.assertEqual([r["label"] for r in item["linked_sources"]], ["图 3", "表 4", "式 20"])
        self.assertTrue(all(r["navigation_only"] for r in item["linked_sources"]))

    def test_independent_method_summary_and_missing_sources(self):
        pages=[dict(page=1,text=LEFT),dict(page=2,text=RIGHT)]
        row=dict(claim_zh="主张",method_zh="实际操作",limit_zh="范围",
                 method_page=1,method_quote=LEFT,claim_page=2,claim_quote=RIGHT)
        def read(block):
            return links.checks({"method_checks":[None,row]},block,
                                {p["page"]:w._normalize_quote(p["text"]) for p in pages},w._normalize_quote)
        self.assertEqual(len(read(pages)[0]["anchors"]),2)
        self.assertEqual(len(read(pages[:1])[0]["anchors"]),1)
        self.assertFalse(read([]))

    def test_pdf_number_only_with_unique_label(self):
        with fitz.open() as doc:
            page = doc.new_page()
            page.insert_text((50,70),"Figure 12. Measurements")
            page.insert_text((50,100),"k = 0.5     (3)")
            def locate_label(kind,label):
                return storage._reference_boxes(page,storage._page_words(page),
                      {"kind":kind,"label":label,"quote":"not locatable in the word stream"})
            self.assertTrue(locate_label("figure","图 12"))
            self.assertTrue(locate_label("equation","式 3"))
            self.assertFalse(locate_label("figure","图 1"))
            page.insert_text((50,150),"Figure 12. Ambiguous copy")
            self.assertFalse(locate_label("figure","图 12"))

    def test_visible_entry_for_verified_phrase_with_attached_citation(self):
        with fitz.open() as doc:
            page = doc.new_page()
            page.insert_text((40,90), LEFT + "39,40")
            def locate():
                return storage._quote_fragment(page, storage._page_words(page), LEFT.lower())
            span, rectangles = locate()
            self.assertTrue(rectangles)
            self.assertEqual(span, LEFT.lower().rsplit(" ",1)[0])
            page.insert_text((40,125), LEFT + "55")
            self.assertEqual(locate(), ("", []))

