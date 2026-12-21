"""Bounded open research XML ingestion and attribution, with no live credentials."""
from unittest import TestCase
from unittest.mock import Mock, patch

from reviewdesk import literature as lit, public_text as pt, workflow as w

METHOD = "Sensor calibration was evaluated on several independently selected devices from the second batch."
BODY = METHOD + " Three batches of test devices were assembled on separate days."
CLAIM = "Calibrating the sensors on the same devices improved accuracy."
XML = f"""<article article-type="research-article"><front><article-meta>
<article-id pub-id-type="pmcid">PMC123456</article-id><article-id pub-id-type="doi">10.1234/abc</article-id>
<pub-date pub-type="epub"><year>2021</year><month>04</month><day>01</day></pub-date></article-meta></front>
<body><sec><title>Methods</title><sec><title>Validation</title><p>{BODY}</p></sec></sec>
<sec><title>Author response</title><p>{BODY} text to omit</p></sec></body>
<sub-article><body><sec><title>Comment</title><p>{BODY} text to omit</p></sec></body></sub-article></article>""".encode()
META = dict(id="L1", pmcid="PMC123456", doi="10.1234/abc", date="2021-04-01",
            title="Sensor validation",abstract="We examined measurement variation in calibration tests. " * 4)
ROW = dict(page=1,quote=CLAIM,id="L1",axis="method",abstract_quote=METHOD,comparison_zh="对照条件不同",
           boundary_zh="测量精度需独立验证",comment_zh="复测能否支持外推？",comment_en="Do repeat tests generalize?")


class TextTests(TestCase):
    def test_identity_date_and_body_only(self):
        texts = pt.passages(XML,META,{"sensor"},"2023-01-01")
        self.assertEqual(texts,[dict(section="Methods / Validation",type="method",text=BODY)])
        for raw in [b'<!ENTITY dangerous "bad">'+XML, XML.replace(b"123456",b"123467"),
                    XML.replace(b"abc",b"def"),XML.replace(b"research-article",b"review-article"),
                    XML.replace(b"2021",b"2024"),b"\x00"+XML,b"a"*(pt.MAX_BYTES+1)]:
            self.assertFalse(pt.passages(raw,META,{"sensor"},"2023-01-01"))

    def test_metadata_constrains_access(self):
        base = dict(source="MED",pmcid=META["pmcid"],doi=META["doi"],title=META["title"],
                    firstPublicationDate=META["date"],abstractText=META["abstract"])
        for meta in [dict(license="cc by"),dict(license="cc by-nc",isOpenAccess="Y"),
                     dict(license="cc by",isOpenAccess="Y",pmcid="PMC123/a")]:
            item = lit._article({**base,**meta},"","2023-01-01",set())
            self.assertNotIn("pmcid",item)
        self.assertIn("pmcid",lit._article(dict(base,license="cc by",isOpenAccess="Y"),"","2023-01-01",set()))
        with self.assertRaises(ValueError):
            pt._read("PMC1?url=https://invalid")

    def test_uses_body_only_if_quote_is_in_same_paper(self):
        report = dict(records=[META.copy(),dict(META,id="L2",pmcid="PMC123457",doi="10.1234/def")],
                      queries=[["sensor"]], comparisons=[], until="2023-02-02")
        with patch.object(pt,"_read", return_value=XML):
            pt.enrich(report,"Sensor",{})
        self.assertEqual(report["fulltext"]["usable"],1)
        bot=Mock()
        bot.complete.return_value=dict(comparisons=[dict(ROW,id="L2"), ROW])
        result=lit.compare(report,bot,[dict(page=1,text=CLAIM)],{1:w._normalize_quote(CLAIM)},"English",w._anchor_issues)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["public_comparison"]["source_type"],"body")
        self.assertEqual(result[0]["public_comparison"]["id"],"L1")
        self.assertEqual(report["discarded"],1)

    def test_timeout_fallback_and_cap(self):
        report = dict(records=[META.copy() for _ in range(4)],queries=[],until="2022-01-01")
        with patch.object(pt,"_read",side_effect=TimeoutError) as read:
            pt.enrich(report,"Sensor",{})
        self.assertEqual(read.call_count,2)
        self.assertEqual(report["fulltext"]["failed"],2)
        self.assertEqual(report["records"][0]["abstract"],META["abstract"])

    def test_same_paper_body_verification_is_attributed_and_card_only(self):
        comparison = dict(ROW, doi=META["doi"])
        report = dict(records=[dict(META, passages=[dict(section="Methods", text=BODY)])],
                      fulltext={}, comparisons=[comparison])
        bot = Mock()
        row = dict(axis="method", passage="L1.1", quote=METHOD, relation="limits", reason_zh="试验条件不同")
        bot.complete.return_value = dict(checks=[dict(row, quote=CLAIM), dict(row, passage="L2.1")])
        pt.verify(report, bot)
        self.assertNotIn("body_check", comparison)
        bot.complete.return_value = dict(checks=[row])
        pt.verify(report, bot)
        self.assertEqual(comparison["body_check"]["pmcid"], META["pmcid"])
        self.assertEqual(comparison["body_check"]["quote"], METHOD)
        self.assertEqual(comparison["comment_en"], ROW["comment_en"])
        self.assertEqual(report["fulltext"]["matched"], 1)

    def test_fulltext_requires_separate_search_authorization(self):
        with patch.object(pt,"_read") as read, self.assertRaises(w.WorkflowError):
            w.run_workflow(mode="review",pages=[{"page":1,"text":CLAIM}],
                           settings=dict(provider="deepseek",model="deepseek-flash",api_key="fixture"),
                           allow_remote=True,review_depth="standard",literature_fulltext=True)
        read.assert_not_called()

