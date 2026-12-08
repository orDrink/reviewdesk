"""Check the synthetic journal link path without making network requests."""

import base64
import unittest
from urllib.parse import quote
from unittest.mock import patch

from reviewdesk.mail_download import download_pdf, resolve_manuscript_url
from reviewdesk.mail_source import MAIL_DEFAULTS, _body_and_link


class ManuscriptLinkTest(unittest.TestCase):
    def test_gateway_and_tracking_unwrap_without_network(self):
        target = "https://www.editorialmanager.com/fixture/l.asp?i=123&l=fixture-token"
        tracker = "https://track.editorialmanager.com/CL0/" + quote(target, safe=":") + "/1/fixture"
        wrapped = quote(base64.encodebytes(tracker.encode()).decode(), safe="")
        entry = "https://gw.zju.edu.cn/linkserver?dest=" + wrapped
        self.assertEqual(resolve_manuscript_url(entry), target)
        plain = f"To view the manuscript, please click here: [View Submission]({entry})"
        self.assertEqual(_body_and_link(plain, b"PLAIN", MAIL_DEFAULTS)[1], target)
        html = f'<p>To view the manuscript, please <a href="{entry}">click here</a>.</p>'
        self.assertEqual(_body_and_link(html, b"HTML", MAIL_DEFAULTS)[1], target)

    def test_login_and_untrusted_redirect_fall_back_to_manual(self):
        entry = "https://www.editorialmanager.com/fixture/l.asp"
        with patch("reviewdesk.mail_download._fetch", return_value=("redirect", "https://unknown.example/doc.pdf")) as fetch:
            self.assertIsNone(download_pdf(entry))
            self.assertEqual(fetch.call_count, 1)
        with patch("reviewdesk.mail_download._fetch", return_value=("html", b'<input type="password">')) as fetch:
            self.assertIsNone(download_pdf(entry))
            self.assertEqual(fetch.call_count, 1)
        self.assertIsNone(resolve_manuscript_url(entry + "?action=accept"))


if __name__ == "__main__":
    unittest.main()
