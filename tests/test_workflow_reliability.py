"""Use synthetic model and IMAP transports to check interruption recovery."""

import json
import socket
import unittest
from contextlib import nullcontext
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from reviewdesk import translation, workflow
from reviewdesk.mail_source import MailItem, MailSource, MailSourceError
from reviewdesk.mail_subscription import MailSubscription


class Cancelled(Exception):
    pass


class ModelReliabilityTest(unittest.TestCase):
    settings = {"provider": "ollama", "model": "synthetic-model"}
    remote_settings = {"provider": "deepseek", "model": "deepseek-flash", "api_key": "synthetic-key"}

    @staticmethod
    def _http_error(status, headers=None):
        return HTTPError("https://fixture.invalid", status, "private fixture diagnostics", headers or {}, None)

    @staticmethod
    def _reply(data):
        return json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(data)}}]}).encode()

    def test_review_keeps_successful_section_and_retries_gateway_failure(self):
        pages = [{"page": number, "text": f"Synthetic evidence on page {number}."} for number in (1, 2)]
        calls = []

        def send(_client, request, **_kwargs):
            payload = json.loads(request["messages"][1]["content"])
            task = payload["task"]
            if task == "review_block":
                number = payload["source"][0]["page"]
                calls.append((task, number))
                if number == 2 and calls.count((task, number)) == 1:
                    raise self._http_error(522)
                return self._reply({"synopsis": f"Evidence on page {number}.", "issues": []})
            self.assertEqual(task, "synthesize_review")
            self.assertEqual(len(payload["synopses"]), 2)
            calls.append((task, None))
            return self._reply({"summary_zh": "合成测试摘要。", "summary_en": "Synthetic summary.",
                                "recommendation": "minor_revision", "recommended_indices": []})

        with (
            patch.object(workflow, "_review_blocks", return_value=[[page] for page in pages]),
            patch.object(workflow.ChatClient, "_post", autospec=True, side_effect=send),
            patch.object(workflow.ChatClient, "_wait_before_retry") as wait,
        ):
            result = workflow.run_workflow(mode="review", pages=pages, settings=self.remote_settings, allow_remote=True)
        self.assertEqual(calls, [("review_block", 1), ("review_block", 2), ("review_block", 2), ("synthesize_review", None)])
        self.assertEqual(result["coverage"]["reviewed_pages"], 2)
        self.assertEqual(result["review"]["recommendation"], "minor_revision")
        self.assertEqual(wait.call_count, 1)

    def test_persistent_gateway_error_retries_a_bounded_number_of_times(self):
        client = workflow.ChatClient(self.remote_settings, True)
        failures = [self._http_error(522) for _ in range(3)]
        with (
            patch.object(client, "_post", side_effect=failures) as send,
            patch.object(client, "_wait_before_retry") as wait,
        ):
            with self.assertRaisesRegex(workflow.TransientModelError, "522") as captured:
                client.complete({"task": "review_block"})
        self.assertEqual(send.call_count, 3)
        self.assertEqual(wait.call_count, 2)
        self.assertNotIn("private fixture diagnostics", str(captured.exception))

    def test_rate_limit_honors_the_servers_retry_after(self):
        client = workflow.ChatClient(self.remote_settings, True)
        with (
            patch.object(client, "_post", side_effect=[self._http_error(429, {"Retry-After": "3"}),
                                                      self._reply({"ok": True})]),
            patch.object(client, "_wait_before_retry") as wait,
        ):
            self.assertEqual(client.complete({"task": "review_block"}), {"ok": True})
        wait.assert_called_once_with(3)

    def test_gateway_retry_cannot_extend_request_deadline(self):
        client = workflow.ChatClient({**self.remote_settings, "timeout": 5}, True)
        with (
            # Deadline, request start/end, then the remaining retry budget.
            patch.object(workflow, "monotonic", side_effect=[0, 0, 4.5, 4.5]),
            patch.object(client, "_post", side_effect=self._http_error(522)) as send,
            patch.object(client, "_wait_before_retry") as wait,
        ):
            with self.assertRaisesRegex(workflow.TransientModelError, "522"):
                client.complete({"task": "review_block"})
        self.assertEqual(send.call_count, 1)
        self.assertEqual(send.call_args.kwargs["deadline"], 5)
        self.assertEqual(client.usage.summary()["request_ms"], 4500)
        wait.assert_not_called()

    def test_rate_limit_with_long_retry_after_preserves_the_rate_limit(self):
        client = workflow.ChatClient(self.remote_settings, True)
        with (
            patch.object(client, "_post", side_effect=self._http_error(429, {"Retry-After": "120"})) as send,
            patch.object(client, "_wait_before_retry") as wait,
        ):
            with self.assertRaisesRegex(workflow.TransientModelError, "速率限制"):
                client.complete({"task": "review_block"})
        self.assertEqual(send.call_count, 1)
        wait.assert_not_called()

    def test_gateway_retries_are_disabled_for_the_quick_connection_test(self):
        client = workflow.ChatClient(self.remote_settings, True)
        with patch.object(client, "_post", side_effect=self._http_error(522)) as send:
            with self.assertRaisesRegex(workflow.WorkflowError, "522"):
                client.complete({"task": "test"}, max_tokens=512)
        self.assertEqual(send.call_count, 1)

    def test_review_does_not_retry_authentication_or_dns_failures(self):
        errors = [(self._http_error(401), "API 密钥"),
                  (URLError(socket.gaierror("private fixture diagnostics")), "无法解析")]
        for error, expected in errors:
            with self.subTest(error=type(error).__name__):
                client = workflow.ChatClient(self.remote_settings, True)
                with patch.object(client, "_post", side_effect=error) as send:
                    with self.assertRaisesRegex(workflow.WorkflowError, expected):
                        client.complete({"task": "review_block"})
                self.assertEqual(send.call_count, 1)

    def test_cancel_during_gateway_backoff_stops_the_next_request(self):
        cancelled = False

        def check_cancelled():
            if cancelled:
                raise Cancelled()

        def cancel_during_wait(_seconds):
            nonlocal cancelled
            cancelled = True

        client = workflow.ChatClient(self.remote_settings, True, check_cancelled=check_cancelled)
        with (
            patch.object(client, "_post", side_effect=self._http_error(522)) as send,
            patch.object(workflow, "sleep", side_effect=cancel_during_wait),
        ):
            with self.assertRaises(Cancelled):
                client.complete({"task": "review_block"})
        self.assertEqual(send.call_count, 1)

    def test_cancelled_request_never_retries_after_transport_failure(self):
        cancelled = False

        def check_cancelled():
            if cancelled:
                raise Cancelled()

        def reject_first_request(*args, **kwargs):
            nonlocal cancelled
            cancelled = True
            raise HTTPError("http://localhost.invalid", 400, "fixture", {}, None)

        client = workflow.ChatClient(self.settings, False, check_cancelled=check_cancelled)
        with patch.object(client.opener, "open", side_effect=reject_first_request) as send:
            with self.assertRaises(Cancelled):
                client.complete({"task": "test"})
        self.assertEqual(send.call_count, 1)

    def test_dns_failure_has_actionable_hint_without_transport_details(self):
        client = workflow.ChatClient(self.settings, False)
        error = URLError(socket.gaierror("fixture diagnostics that must not be displayed"))
        with patch.object(client.opener, "open", side_effect=error):
            with self.assertRaisesRegex(workflow.WorkflowError, "核对 API 地址和网络连接") as captured:
                client.complete({"task": "test"})
        self.assertNotIn("fixture diagnostics", str(captured.exception))

    def test_slow_response_stops_at_deadline_between_chunks(self):
        class FixtureResponse:
            def read1(self, _size):
                return b"x"

        client = workflow.ChatClient({**self.settings, "timeout": 5}, False)
        with (
            patch.object(client.opener, "open", return_value=nullcontext(FixtureResponse())),
            # Per-request stopwatch surrounds the transport's own deadline checks.
            patch.object(workflow, "monotonic", side_effect=[0.0, 0.0, 0.5, 5.5, 5.5]),
        ):
            with self.assertRaisesRegex(workflow.WorkflowError, "模型请求超时"):
                client.complete({"task": "test"})

    def test_retranslates_verified_full_abstract_when_initial_output_uses_fragment(self):
        fragment = "This synthetic experiment compares two samples."
        source = fragment + " The samples followed identical test conditions."
        metadata = {"abstract": source, "keywords": "reproducibility"}
        pages = [{"text": "Abstract: " + source + "\nKeywords: reproducibility"}]
        reply = {"abstract": {"source": fragment, "translation": "片段译文"}}
        with (
            patch.object(workflow, "ChatClient"),
            patch.object(workflow, "_structured", return_value=reply),
            patch.object(workflow, "_translate", side_effect=["完整译文", "可复现性"]) as direct,
        ):
            result = translation.front_matter(pages, metadata, "简体中文", {}, False)
        self.assertEqual(result["abstract"], {"source": source, "translation": "完整译文"})
        self.assertEqual(result["keywords"], {"source": ["reproducibility"], "translation": ["可复现性"]})
        self.assertEqual([call.args[2] for call in direct.call_args_list], [source, "reproducibility"])


class MailRecoveryTest(unittest.TestCase):
    def test_scan_keeps_completed_prefix_and_retries_first_unread_uid(self):
        class FixtureSource(MailSource):
            disconnected = True
            reads = []

            def __enter__(self):
                self.uidvalidity = "42"
                return self

            def _uid(self, *_args):
                return [b"3 4 15"]

            def _read(self, uid):
                self.reads.append(uid)
                if uid == 4 and self.disconnected:
                    raise MailSourceError("读取 IMAP 邮箱失败。")
                return MailItem(uid, "synthetic notice", f"<{uid}@journal.example>", {"title": "Fixture"})

        class State:
            def mail_subscription(self):
                return {}

            def save_mail_subscription(self, _data):
                pass

        class Library:
            def import_mail(self, _digest, _fields, _links):
                return "created", "synthetic manuscript"

        scheduler = MailSubscription(State(), Library(), None)
        scheduler.configure({"host": "imap.journal.example", "username": "reviewer", "password": "fixture"})
        with patch("reviewdesk.mail_subscription.MailSource", FixtureSource):
            scheduler._scan(scheduler.generation)
            self.assertEqual(scheduler.cursor, {"uidvalidity": "42", "last_uid": 3})
            self.assertEqual(scheduler.status["last_imported"], 1)
            self.assertTrue(scheduler.status["last_error"])
            self.assertFalse(scheduler.status["last_success_at"])
            FixtureSource.disconnected = False
            scheduler._scan(scheduler.generation)
        self.assertEqual(FixtureSource.reads, [3, 4, 4, 15])
        self.assertEqual(scheduler.cursor, {"uidvalidity": "42", "last_uid": 15})
        self.assertEqual(scheduler.status["last_imported"], 2)
        self.assertEqual(scheduler.status["last_error"], "")
        self.assertTrue(scheduler.status["last_success_at"])


if __name__ == "__main__":
    unittest.main()
