"""Synthetic checks of the mail PDF download boundary."""

import base64
from io import BytesIO
import socket
from time import monotonic
import unittest
from unittest.mock import patch
from urllib.parse import quote

from reviewdesk import mail_download as reader


DIRECT = "https://www.editorialmanager.com/demo/l.asp?i=123&l=SYNTHETIC"
PDF = ("sample.pdf", b"%PDF-1.7\nsynthetic content\n%%EOF\n")


class DownloadTests(unittest.TestCase):
    def test_wrapped_editorial_manager_url_is_unwrapped_offline(self):
        tracker = "https://track.editorialmanager.com/CL0/" + quote(DIRECT, safe=":") + "/1/SYNTHETIC"
        encoded = quote(base64.encodebytes(tracker.encode("ascii")).decode("ascii"), safe="")
        gateway = "https://gw.zju.edu.cn/linkserver?display=1\\&dest=" + encoded
        with patch.object(reader.socket, "getaddrinfo", side_effect=AssertionError("offline expected")):
            self.assertEqual(reader.resolve_manuscript_url(gateway), DIRECT)

    def test_known_actions_and_unapproved_hosts_are_not_resolved(self):
        for url in (
            DIRECT.replace("https://", "http://"),
            DIRECT.replace(".com/", ".com.invalid/"),
            DIRECT.replace(".com/", ".com:444/"),
            DIRECT.replace("/demo/", "/demo/AcceptInvitation/"),
            DIRECT + "&action=declinereview",
            "https://track.editorialmanager.com/open-pixel",
            "https://downloads.example.test/paper.pdf",
        ):
            with self.subTest(url=url):
                self.assertIsNone(reader.resolve_manuscript_url(url))
        self.assertEqual(
            reader.resolve_manuscript_url("https://downloads.example.test/paper.pdf", ("downloads.example.test",)),
            "https://downloads.example.test/paper.pdf",
        )
        self.assertIsNone(reader.resolve_manuscript_url(
            "https://a.downloads.example.test/paper.pdf", ("downloads.example.test",),
        ))

    def test_labels_mark_manuscripts_without_invitation_actions(self):
        for label in (
            "View Submission", "Download PDF", "View/Download PDF", "PDF", "Manuscript File",
            "查看稿件", "下载主稿", "To view the manuscript, please click here:",
        ):
            with self.subTest(label=label):
                self.assertTrue(reader.is_manuscript_download_label(label))
        for label in ("Accept Invitation", "Decline Review", "Download supplementary PDF", "审稿意见 PDF", "Here"):
            with self.subTest(label=label):
                self.assertFalse(reader.is_manuscript_download_label(label))

    def test_downloader_follows_one_landing_link_without_other_requests(self):
        with patch.object(reader, "_fetch", side_effect=[
            ("html", b'<a href="/demo/decline.asp">Decline</a><a href="paper.pdf">Download PDF</a>'),
            ("redirect", "https://downloads.example.test/paper.pdf"),
            ("pdf", PDF),
        ]) as fetch:
            self.assertEqual(reader.download_pdf(DIRECT, ("downloads.example.test",)), PDF)
            self.assertEqual([call.args[0] for call in fetch.call_args_list], [
                DIRECT, "https://www.editorialmanager.com/demo/paper.pdf", "https://downloads.example.test/paper.pdf",
            ])

    def test_ambiguous_landing_and_invalid_redirect_wait_for_manual_upload(self):
        for response in (
            ("html", b'<input type="PASSWORD"><a href="a.pdf">Download PDF</a>'),
            ("html", b'<a href="a.pdf">Download PDF</a><a href="b.pdf">View Manuscript</a>'),
            ("redirect", "https://unapproved.example.test/paper.pdf"),
        ):
            with self.subTest(response=response), patch.object(reader, "_fetch", return_value=response) as fetch:
                self.assertIsNone(reader.download_pdf(DIRECT))
                self.assertEqual(fetch.call_count, 1)

    def test_dns_mixed_internal_answers_are_refused(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443))
        internal = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("10.0.0.1", 443))
        with patch.object(reader.socket, "getaddrinfo", return_value=[public, internal]):
            self.assertEqual(reader._public_addresses("downloads.example.test", monotonic() + 1), [])
        with patch.object(reader.socket, "getaddrinfo", return_value=[public, public]):
            self.assertEqual(reader._public_addresses("downloads.example.test", monotonic() + 1), [
                (socket.AF_INET, ("8.8.8.8", 443)),
            ])

    def test_payload_size_is_checked_with_or_without_content_length(self):
        class Response(BytesIO):
            headers = {}

        with Response(b"body") as response:
            self.assertEqual(reader._payload(response, b"head", 8, monotonic() + 1), b"headbody")
        with Response(b"body-over-limit") as response:
            self.assertIsNone(reader._payload(response, b"head", 8, monotonic() + 1))
        with Response(b"body") as response:
            response.headers = {"Content-Length": "21"}
            self.assertIsNone(reader._payload(response, b"head", 8, monotonic() + 1))


if __name__ == "__main__":
    unittest.main()
