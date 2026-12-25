import json
import tempfile
import unittest
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient
from reviewdesk import diagnostics, review_followup as follow, review_grounding as grounding, review_stages
from reviewdesk.app import create_app


ANSWER = "The measurement used five independent cells."
ORIGINAL = "How many independent cells were used?"
MARKER = "PrivateFixtureExample"


def setup_document(client):
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Capacity was evaluated. " + MARKER)
        pdf.new_page().insert_text((72, 72), ANSWER)
        m = client.post("/api/manuscripts", files={"files": (MARKER+".pdf", pdf.tobytes(), "application/pdf")}).json()
    fid = m["files"][0]["id"]
    store = client.app.state.desk.state
    job = store.create_job(m["id"], fid, "review", MARKER)
    row = dict(page=1, quote="Capacity was evaluated.", comment=ORIGINAL, comment_zh="独立电池有多少？",
               comment_en=ORIGINAL, audit_page=2, audit_quote=ANSWER, recommended=True, kind="core",
               verified=True, severity="major", category="methods", audit_status="keep")
    data = dict(issues=[row], summary_en="Study overview", recommendation="undecided",
                coverage={"review_depth": "standard", "api_usage": {"requests": 2}, "review_engine": "codex",
                          "answer_check": {"status": "ok", "later": 1}, "extra": MARKER},
                markdown="Original review "+MARKER)
    store.finish_job(job, [("review", "English", data)], "Completed "+MARKER)
    return m["id"], fid, job["id"], store.artifacts(m["id"])[0]["id"]


class Evidence(unittest.TestCase):
    def test_repeated_query_terms_do_not_hide_answer(self):
        pages = {1: "Our experiment on batteries was replicated.", 2: "Question: "+ORIGINAL, 11: ANSWER}
        item = dict(page=1, quote=pages[1], comment=ORIGINAL, index=0, kind="core")
        grounding.prepare(pages, [item], [item], {})
        self.assertIn(11, [r["page"] for r in item["source_hits"]])
        refs = follow.passages(pages, [item], 850, whole=False)
        self.assertTrue(follow.citation({"page": 11, "quote": ANSWER}, refs))
        self.assertIsNone(follow.citation({"page": 2, "quote": ANSWER}, refs))

    def test_final_text_checked_not_just_original_anchor(self):
        rows = [dict(page=1, quote="Our experiment", comment_en=ORIGINAL, comment=ORIGINAL,
                     comment_zh="独立电池有多少？", recommended=True, kind="core", severity="major") for _ in range(4)]
        def run(client, data, check, **options):
            self.assertEqual(4, len(data["questions"]))
            return dict(checks=[dict(index=i, status=s, page=8 if i!=2 else 6, quote=ANSWER,
                                 reason_zh="独立电池数量见后文", comment_zh="各组如何分配？", comment_en="How were cells allocated?")
                                for i,s in enumerate(("answered", "partial", "answered", "open"))])
        selected, cov = rows.copy(), {}
        follow.resolve(type("Client", (), {"extended": True}), run, rows, selected,
                       {1:"Our experiment", 8:ANSWER}, cov)
        self.assertEqual([rows[1], rows[3]], selected)
        self.assertEqual(8, rows[0]["audit_page"])
        self.assertTrue(rows[0]["contradicted"])
        self.assertEqual("How were cells allocated?", rows[1]["comment"])
        self.assertFalse(rows[2].get("contradicted"))
        self.assertEqual("uncertain", rows[2]["audit_status"])
        self.assertEqual("undecided", review_stages.guard_decision(dict(recommendation="reject"), selected, cov)["recommendation"])

    def test_report_no_free_text(self):
        job = dict(error="timeout "+MARKER, mode=MARKER, message=MARKER, model=MARKER, state="failed")
        data = diagnostics.report(job, {"coverage":{"review_engine": MARKER,"api_usage":{"requests":MARKER}}},
                                  MARKER, {"audit_status":MARKER,"quote":MARKER})
        self.assertNotIn(MARKER,json.dumps(data))
        self.assertEqual(data["error_group"],"timeout")


class Interaction(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        c = TestClient(create_app(temp.name, start_mail=False), base_url="http://127.0.0.1")
        self.client = c.__enter__()
        self.addCleanup(c.__exit__,None,None,None)
        self.m, self.fid, self.job, self.art = setup_document(c)
        self.base = "/api/artifacts/"+self.art
        self.post = c.post

    def test_feedback_is_whitelisted(self):
        url = "/api/jobs/"+self.job+"/diagnostics?category=context&key=ai:0&where=later&expected="+MARKER
        preview = self.client.get(url)
        self.assertEqual(preview.status_code,200)
        self.assertEqual(preview.json()["finding"]["evidence_position"],"later")
        self.assertEqual(preview.json()["reviewer_observation"], {"position":"later","resolution":"unknown"})
        for secret in [self.job,self.fid,self.m,self.art,ORIGINAL,ANSWER,MARKER]:
            self.assertNotIn(secret, preview.text)
        download = self.client.get(url+"&download=true")
        self.assertEqual(preview.content, download.content)
        self.assertIn("attachment",download.headers["content-disposition"])

    def test_remote_requires_permission_and_bound_file(self):
        route = "/api/files/"+self.fid+"/discuss"
        req = dict(engine="codex", target=self.client.get("/api/settings").json()["codex_target"],
                   question="第2页已经回答了吗？", artifact_id=self.art, key="ai:0")
        with patch("reviewdesk.workflow.ChatClient") as cl:
            self.assertEqual(self.post(route,json=req).status_code,403)
            req["allow_ai"]=True
            self.assertEqual(self.post(route,json=req).status_code,403)
            req["allow_remote"]=True
            self.assertEqual(self.post(route,json={**req,"target":"0"*64}).status_code,409)
            other=setup_document(self.client)
            self.assertEqual(self.post(route,json={**req,"artifact_id":other[-1]}).status_code,400)
            cl.assert_not_called()
            cl.return_value.complete.return_value = dict(answer="已说明",citations=[
                dict(page=1,quote=ANSWER),dict(page=2,quote=ANSWER)])
            req.update(history=[dict(role="user",text="请核对样本数")])
            result=self.post(route,json=req).json()
            self.assertEqual(result["citations"],[dict(page=2,quote=ANSWER)])
            payload = cl.return_value.complete.call_args.args[0]
            self.assertEqual(req["history"],payload["history"])
            self.assertNotIn("markdown",payload)
            self.assertEqual(payload["finding"]["comment_en"],ORIGINAL)

    def test_explicit_edit_keeps_report_and_rejects_stale_edit(self):
        req=dict(key="ai:0", previous_en=ORIGINAL,previous_zh="独立电池有多少？",en="How were cells allocated?",zh="如何分组？")
        route=self.base+"/revise-candidate"
        result=self.post(route,json=req)
        self.assertEqual(result.json()["issues"][0]["comment_en"],req["en"])
        self.assertEqual(self.post(route,json=req).status_code,409)
        self.assertEqual(self.client.get(self.base).json()["data"]["markdown"],"Original review "+MARKER)
        draft=self.post(self.base+"/compose",json=dict(selected=["ai:0"],display_language="bilingual",include_requests=False,
                                                     summary_zh="",summary_en="",recommendation="undecided"))
        self.assertIn(req["en"],draft.json()["data"]["markdown"])
        self.assertNotIn(ORIGINAL,draft.json()["data"]["markdown"])

    def test_paper_and_review_scope_stay_with_current_file(self):
        url = "/api/files/"+self.fid+"/discuss"
        other = setup_document(self.client)
        req = dict(engine="codex", target=self.client.get("/api/settings").json()["codex_target"],
                   question="意见 #1 在后文回答了吗？", allow_ai=True, allow_remote=True)
        with patch("reviewdesk.workflow.ChatClient") as cl:
            model = cl.return_value
            model.complete.return_value = dict(answer="已说明",citations=[dict(page=2,quote=ANSWER)])
            for artifact, keys in ((other[-1],["ai:0"]), (self.art,["manual:1"]), (self.art,["ai:12"])):
                response = self.post(url,json={**req,"artifact_id":artifact,"review_keys":keys})
                self.assertEqual(response.status_code,400)
            cl.assert_not_called()
            result = self.post(url,json=req).json()
            self.assertTrue(result["entire"])
            self.assertEqual(result["pages"],[1,2])
            self.assertFalse(model.complete.call_args.args[0]["review_comments"])
            result = self.post(url,json={**req,"artifact_id":self.art,"review_keys":["ai:0"]})
            self.assertEqual(result.status_code,200)
            payload = model.complete.call_args.args[0]
            self.assertEqual(payload["review_comments"][0]["number"],1)
            self.assertEqual(payload["review_comments"][0]["english"],ORIGINAL)
            self.assertNotIn("Original review",json.dumps(payload))
            self.assertNotIn("confidential_comments",payload)

