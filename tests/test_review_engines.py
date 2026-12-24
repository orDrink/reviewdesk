"""Independent, synthetic tests for CLI routing, evidence checks and review choices."""
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from reviewdesk import codex_cli, review_evidence as evidence, workflow
from reviewdesk.app import create_app


def answer(text):
    return json.dumps({"choices":[{"message":{"content":json.dumps(text)}, "finish_reason":"stop"}],
                       "usage":{"prompt_tokens":18, "completion_tokens":3}}).encode()


class EngineTests(unittest.TestCase):
    def test_cli_no_key_needed_and_requires_consent(self):
        config = workflow.engine_settings({"provider":"deepseek","api_key":"do-not-share"}, "codex")
        self.assertEqual(config["api_key"], "")
        self.assertTrue(config["is_remote"])
        with self.assertRaises(workflow.WorkflowError):
            workflow.ChatClient(config, False)
        with patch.object(codex_cli,"executable",return_value="test"), \
             patch.object(codex_cli,"complete",return_value=answer({"ok":True})) as cli, \
             patch.object(workflow.ChatClient, "_post") as http:
            self.assertTrue(workflow.test_connection(config, True)["ok"])
            http.assert_not_called()
            self.assertNotIn("do-not-share", str(cli.call_args))

    def test_hybrid_reserves_audit_and_decision_for_cli(self):
        with self.assertRaises(workflow.WorkflowError):
            workflow.engine_settings({"provider":"compatible","base_url":"https://example.test"}, "hybrid")
        config = workflow.engine_settings({"provider":"deepseek","api_key":"private"}, "hybrid")
        with patch.object(codex_cli,"executable",return_value="test"), \
             patch.object(codex_cli,"complete",return_value=answer({"ok":True})) as cli, \
             patch.object(workflow.ChatClient, "_post",return_value=answer({"ok":True})) as http:
            client = workflow.ChatClient(config, True)
            for stage in ["study_map","review_block","challenge_findings","synthesize_review","editor_check"]:
                client.complete({"task":stage,"source":[]})
            self.assertEqual(http.call_count,2)
            self.assertEqual(cli.call_count,3)
            self.assertNotIn("private", str(cli.call_args_list))
            self.assertEqual(client.usage.summary()["providers"]["codex"]["total"],63)

    def test_cli_rejects_unexpected_tool_event(self):
        with self.assertRaises(codex_cli.CliError):
            codex_cli._response(b'{"type":"item.completed","item":{"type":"command_execution"}}')

    @staticmethod
    def stream(*events):
        return b"\r\n".join(json.dumps(e, ensure_ascii=False).encode() for e in events)

    def test_cli_nonfatal_items_do_not_hide_a_completed_reply(self):
        raw = self.stream(
            {"type":"turn.started"},
            {"type":"item.started","item":{"type":"todo_list","items":[]}},
            {"type":"item.completed","item":{"type":"reasoning"}},
            {"type":"item.completed","item":{"type":"error","message":"private diagnostic"}},
            {"type":"item.completed","item":{"type":"agent_message","phase":"commentary","text":"working"}},
            {"type":"item.completed","item":{"type":"agent_message","phase":"final_answer","text":'{"ok":true}'}},
            {"type":"item.completed","item":{"type":"todo_list","items":[]}},
            {"type":"turn.completed","usage":{"input_tokens":9,"cached_input_tokens":3,"output_tokens":5}})
        result = json.loads(codex_cli._response(raw))
        self.assertEqual(result["choices"][0]["message"]["content"], '{"ok":true}')
        self.assertEqual(result["usage"]["prompt_cache_hit_tokens"],3)
        self.assertNotIn("private diagnostic",str(result))

    def test_cli_legacy_answer_and_unicode_separator(self):
        text = '{"field":"one\u2028two"}'
        raw = self.stream({"type":"item.completed","item":{"type":"agent_message","text":text}},
                          {"type":"turn.completed"})
        self.assertEqual(json.loads(codex_cli._response(raw))["choices"][0]["message"]["content"],text)

    def test_cli_rejects_tools_at_every_stage_even_with_answer(self):
        for stage in ("item.started","item.updated","item.completed"):
            for name in ("command_execution","file_change","mcp_tool_call","web_search",
                         "collab_tool_call","sub_agent_activity","unrecognized",None):
                with self.subTest(stage=stage, name=name), self.assertRaises(codex_cli.CliError) as error:
                    codex_cli._response(self.stream(
                        {"type":stage,"item":{"type":name,"text":"private text"}},
                        {"type":"item.completed","item":{"type":"agent_message","text":"{}"}},
                        {"type":"turn.completed"}))
                self.assertNotIn("private text",str(error.exception))
                if name=="command_execution":
                    self.assertIn(name,str(error.exception))

    def test_cli_cannot_return_partial_or_failed_result(self):
        reply = {"type":"item.completed","item":{"type":"agent_message","text":"{}"}}
        done = {"type":"turn.completed"}
        comment = {"type":"item.completed","item":dict(reply["item"],phase="commentary")}
        for stream in (self.stream(comment,done),self.stream(reply),self.stream(reply,{"type":"turn.failed"}),
                       self.stream({"type":"error"},reply,done),self.stream(done,reply),
                       self.stream({"type":"item.completed","item":{"type":"error"}},done),
                       b'{"type":\n'+self.stream(reply,done)):
            with self.assertRaises(codex_cli.CliError):
                codex_cli._response(stream)

    def test_cli_front_matter_error_reports_stage(self):
        config = workflow.engine_settings({}, "codex")
        with patch.object(codex_cli,"executable",return_value="test"), \
             patch.object(codex_cli,"complete",side_effect=codex_cli.CliError("CLI failure")):
            client = workflow.ChatClient(config,True)
            with self.assertRaisesRegex(workflow.WorkflowError,"摘要翻译.*CLI failure"):
                client.complete({"task":"translate_front_matter"})

    def test_row_group_is_not_the_entire_table(self):
        facts = evidence.table_facts({4:"Table 2: Measured\nTest @ 1  2,001\nTest @ 2  2,002\n"
                                      "Test @ 3  2,003\nOther [4]  2,000"})
        self.assertEqual(facts[0]["sum"],"6006")
        self.assertEqual(facts[0]["if_including_one_other_row"][0]["mean"],"2001.50000")

    def test_repeated_identifiers_across_pages(self):
        facts = evidence.table_facts({1:"\n".join(f"AB-{i}  3  2  1.234{i}" for i in range(5)),
                                      2:"AB-2  3  2  1.5390  0.012"})
        self.assertEqual(facts[0]["n"],5)
        self.assertEqual(facts[-1]["id"],"AB-2")
        items = [{"page":1,"comment_en":"5 samples have mean 1.2100."}]
        evidence.check_selected(items, facts)
        self.assertIn("manual_check",items[0])

    def test_figure_absence_requires_human_confirmation(self):
        item = {"verified":True,"page":5,"comment_en":"No areal loading is given for Figure 2."}
        self.assertEqual(evidence.figure_pages({4:"Fig. 2. Measured data",5:"Figure 2 shows these results."},[item]),[4,5])
        evidence.hold_unsupported([item])
        self.assertEqual(item["audit_status"],"uncertain")

    def test_choices_persist_per_version_and_never_rewrite_draft(self):
        with TemporaryDirectory() as folder:
            app=create_app(folder,start_mail=False)
            with TestClient(app, base_url="http://127.0.0.1") as client:
                mid=client.post("/api/manuscripts",data={"metadata":json.dumps({"title":"Synthetic manuscript"})}).json()["id"]
                data={"language":"English","markdown":"Reviewer text","issues":[
                    {"comment":"Main", "recommended":True},{"comment":"Other"},{"comment":"Needs checking","verified":False}],
                    "overview":[{"key":"design","title":"研究设计","en":"An overall design issue.","zh":"设计问题。"}]}
                refs=["/api/artifacts/"+app.state.desk.state.add_artifact(mid,None,"review","English",data)["id"] for _ in range(2)]
                url=refs[0]
                initial=client.get(url+"/candidates").json()
                self.assertEqual(len(initial["excluded"]),1)
                self.assertEqual(client.post(url+"/vote",json={"key":"ai:2","decision":"accepted"}).status_code,400)
                for key,choice in [("ai:0","rejected"),("ai:1","accepted")]:
                    client.post(url+"/vote",json={"key":key,"decision":choice}).raise_for_status()
                self.assertEqual(client.get(refs[1]+"/candidates").json()["selected"],["ai:0"])
            with TestClient(create_app(folder,start_mail=False),base_url="http://127.0.0.1") as client:
                after=client.get(url+"/candidates").json()
                self.assertEqual(after["selected"],["ai:1"])
                self.assertEqual([i["key"] for i in initial["issues"]],[i["key"] for i in after["issues"]])
                draft=client.post(url+"/compose",json={"selected":after["selected"],"include_overview":True}).json()
                self.assertIn("An overall design issue.",draft["data"]["markdown"])
                self.assertEqual(client.get(url).json()["data"]["markdown"],"Reviewer text")
                client.post(url+"/vote",json={"key":"ai:0","decision":"pending"}).raise_for_status()
                self.assertEqual(client.get(url+"/candidates").json()["selected"],["ai:0","ai:1"])

