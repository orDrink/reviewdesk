"""Offline checks using synthetic research, a fixed HTTP stub and a model stub."""
import gzip
import io
import json
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from reviewdesk import literature as lit, workflow as w

CONFIG = dict(provider="deepseek", model="deepseek-flash", api_key="fixture")
CLAIM = "The same three devices were used for both training and evaluation."
EXCERPT = "Validation on separate devices assessed transfer between production batches."
ARTICLE = dict(source="MED", doi="10.1234/test", title="Testing battery calibration under temperature shifts",
               firstPublicationDate="2020-03-11", abstractText=EXCERPT + " Extra performance "
               "measurements at the same temperature confirmed the difference for a second batch.")
ROW = dict(axis="method", id="L1", page=1, quote=CLAIM, abstract_quote=EXCERPT, comparison_zh="验证设备不同。",
           boundary_zh="同批验证只支持重复性。", comment_en="Can these devices support transfer across batches?",
           comment_zh="同组复测如何支持跨批次推广？", severity="major")


class LiteratureTests(TestCase):
    def test_only_fixed_terms_auto_sent_and_endpoint_bounded(self):
        data = io.BytesIO(gzip.compress(json.dumps({"resultList": {"result": [ARTICLE]}}).encode()))
        data.headers = {"Content-Encoding": "gzip"}
        with patch.object(lit, "build_opener") as client:
            client.return_value.open.return_value = data
            pair = lit.queries("Classified Project Lithium Sulfur Polymer", {1: "private@sample.org"}, [])[0]
            self.assertEqual(pair, ["lithium sulfur", "polymer"])
            self.assertEqual(lit._fetch(pair, "2023-01-01"), [ARTICLE])
            request = client.return_value.open.call_args.args[0]
            url = urlsplit(request.full_url)
            self.assertEqual(url.netloc, "www.ebi.ac.uk")
            self.assertEqual(url.scheme, "https")
            query = parse_qs(url.query)["query"][0]
            self.assertEqual(query, 'TITLE_ABS:"lithium sulfur" AND TITLE_ABS:"polymer" AND '
                                   'FIRST_PDATE:[1900-01-01 TO 2023-01-01] AND HAS_ABSTRACT:Y')
            self.assertIsNone(request.get_header("Authorization"))
            self.assertIsNone(request.data)

    def test_search_filters_and_bounds(self):
        for keyword in ("a@b.org", "x,y,z,k", "site:example", "sensor OR (true)", "10.1234/test"):
            with self.assertRaises(ValueError):
                lit.options("", keyword)
        for dt in ("2035-12-91", "1899-01-01", "9999-01-01"):
            with self.assertRaises(ValueError):
                lit.options(dt)
        for bad in [dict(isRetracted="Y"), dict(pubTypeList={"pubType": ["Peer Review"]}),
                    dict(firstPublicationDate="2023-02-01"), dict(title="Correction to this paper"),
                    dict(doi="https://invalid"), dict(source="PPR"), dict(abstractText="")]:
            self.assertIsNone(lit._article({**ARTICLE, **bad}, "", "2022-01-01", set()))
        self.assertIsNone(lit._article(ARTICLE, ARTICLE["title"] + ".", "2022-01-01", set()))
        with patch.object(lit, "_fetch", return_value=[ARTICLE, ARTICLE]):
            self.assertEqual(lit.search("", {1: "doi:10.1234/test"}, keywords="device")["records"], [])
            lookup = lit.search("", {1: CLAIM}, keywords="device,validation,training")
            self.assertEqual(len(lookup["records"]), 1)
            self.assertEqual(lookup["requests"], 2)
        with patch.object(lit, "_fetch", side_effect=TimeoutError):
            self.assertEqual(lit.search("", {}, keywords="sensor")["status"], "unavailable")
            self.assertEqual(lit.search("", {})["status"], "no_terms")

    def review(self, enabled=True, rows=None, fetch=None):
        def reply(client, data, **kw):
            p = json.loads(data["messages"][1]["content"])
            task = p["task"]
            if task == "study_map":
                result = dict(objective="研究验证偏差", main_claim="方法可跨批推广")
            elif task == "review_block":
                self.assertNotIn(EXCERPT, str(p))
                result = dict(synopsis="Calibration.", issues=[])
            elif task == "compare_literature":
                self.assertIn(EXCERPT, str(p))
                result = dict(comparisons=rows)
            elif task == "check_experiments":
                result = dict(rows=[])
            elif task == "challenge_findings":
                self.assertEqual(p["findings"][0]["public_comparison"]["doi"], ARTICLE["doi"])
                result = dict(checks=[dict(index=0, verdict="keep", basis_zh="数据来自同组")])
            elif task == "synthesize_review":
                result = dict(summary_en="Study.", summary_zh="研究。", recommendation="major_revision",
                              recommended_indices=[0] if p["evidence"] else [])
            else:
                self.fail(task)
            return json.dumps(dict(choices=[dict(message=dict(content=json.dumps(result)),
                                                finish_reason="stop")])).encode()

        with patch.object(lit, "_fetch", return_value=[ARTICLE], side_effect=fetch) as search, \
                patch.object(w.ChatClient, "_post", autospec=True, side_effect=reply):
            x = w.run_workflow(mode="review", pages=[{"page": 1, "text": CLAIM}], settings=CONFIG,
                               review_depth="standard", allow_remote=True, literature_search=enabled,
                               literature_keywords="sensor")
            self.assertEqual(search.call_count, int(enabled))
        return x

    def test_both_quotes_and_provenance_required(self):
        changes = [dict(id="L5"), dict(abstract_quote=CLAIM), dict(page=2),
                   dict(quote=EXCERPT), dict(axis=[]), dict(quote="invented")]
        x = self.review(rows=[{**ROW, **v} for v in changes])
        self.assertEqual(x["issues"], [])
        self.assertEqual(x["coverage"]["literature"]["status"], "unmatched")
        y = self.review(rows=[ROW, ROW])
        self.assertEqual(len(y["issues"]), 1)
        self.assertTrue(y["issues"][0]["recommended"])
        self.assertEqual(y["issues"][0]["review_pass"], "literature")
        self.assertEqual(y["coverage"]["literature"]["comparisons"][0]["quote"], CLAIM)
        self.assertFalse(self.review(rows=[dict(ROW, comment_en="", comment_zh="")])["issues"])

    def test_consent_and_graceful_failure(self):
        self.assertNotIn("literature", self.review(False)["coverage"])
        for kw in [dict(mode="translate", review_depth="standard"), dict(mode="review", review_depth="quick")]:
            with self.assertRaises(w.WorkflowError):
                w.run_workflow(**kw, settings=CONFIG, pages=[{"page": 1, "text": CLAIM}],
                               literature_search=True, allow_remote=True)
        for result, status in [(self.review(fetch=TimeoutError), "unavailable"), (self.review(), "model_failed")]:
            self.assertEqual(result["coverage"]["literature"]["status"], status)
            self.assertIn("review", result)

    def test_malformed_audit_splits_and_never_approves_unchecked_claim(self):
        with patch.object(w, "_structured", side_effect=w.ModelReplyError("incomplete")):
            x = w._audit_structured(None, {"findings": [dict(index=1), dict(index=3)]}, None, max_tokens=500)
        self.assertEqual(x["incomplete_checks"], 2)
        self.assertEqual({i["verdict"] for i in x["checks"]}, {"uncertain"})

