"""Use synthetic model and IMAP transports to check interruption recovery."""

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
            patch.object(workflow, "monotonic", side_effect=[0.0, 0.5, 5.5]),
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
