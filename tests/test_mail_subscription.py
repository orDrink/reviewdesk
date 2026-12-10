"""Exercise the mailbox-to-manuscript workflow with an isolated IMAP fixture."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from reviewdesk.app import create_app
from reviewdesk.mail_source import MailItem, MailScan


SETTINGS = {
    "host": "imap.journal.example", "username": "reviewer@journal.example",
    "sender_filters": ["@journal.example"], "password_env": "REVIEWDESK_TEST_MAIL_PASSWORD",
}
PAPER = {
    "title": "Fixture manuscript", "manuscript_number": "DEMO-123",
    "journal": "Example Journal", "due_date": "2030-04-25",
}


def wait_for_sync(client):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        status = client.get("/api/mail/settings").json()["status"]
        if not status["running"]:
            return status
        sleep(0.02)
    raise AssertionError("The mock IMAP sync did not finish.")


class MailWorkflowTest(unittest.TestCase):
    def test_incremental_sync_merges_and_accepts_pdf(self):
        scans = []
        messages = [
            MailItem(2),
            MailItem(7, "Synthetic notice body", "<a@journal.example>", PAPER.copy()),
            MailItem(8, "Repeated notice", "<a@journal.example>", PAPER.copy()),
        ]

        class FixtureMailbox:
            def __init__(self, settings, password):
                assert settings["host"] == SETTINGS["host"] and password == "fixture-only"

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

            def scan(self, epoch, cursor):
                scans.append((epoch, cursor))
                return MailScan("47", [item for item in messages if item.uid > cursor], False)

        with TemporaryDirectory() as directory, patch("reviewdesk.mail_subscription.MailSource", FixtureMailbox):
            with TestClient(create_app(directory), base_url="http://127.0.0.1") as client:
                self.assertFalse(client.get("/api/mail/settings").json()["enabled"])
                response = client.put("/api/mail/settings", json={**SETTINGS, "password": "fixture-only"})
                self.assertTrue(response.is_success, response.text)
                self.assertTrue(response.json()["password_configured"])
                self.assertNotIn("fixture-only", response.text)
                self.assertEqual(client.post("/api/mail/test").status_code, 200)
                self.assertEqual(client.post("/api/mail/sync").status_code, 202)
                status = wait_for_sync(client)
                self.assertEqual((status["last_imported"], status["last_scanned"], status["last_error"]), (1, 3, ""))
                self.assertEqual(scans, [("", 0)])
                item, = client.get("/api/manuscripts").json()
                self.assertTrue(item["awaiting_pdf"])
                self.assertEqual(item["metadata_sources"]["due_date"], "邮箱订阅")
                detail_url = "/api/manuscripts/" + item["id"]
                self.assertEqual(client.get(detail_url).json()["files"], [])
                self.assertTrue(client.patch(detail_url, json={"due_date": "2030-04-28"}).is_success)
                self.assertNotIn(b"fixture-only", Path(directory, "workflow.sqlite3").read_bytes())

            messages.append(MailItem(12, "Synthetic reminder", "<b@journal.example>",
                                     {**PAPER, "manuscript_number": "demo-123", "keywords": "Synthetic term",
                                      "due_date": "2030-04-29"}))
            with patch.dict(os.environ, {SETTINGS["password_env"]: "fixture-only"}):
                with TestClient(create_app(directory), base_url="http://127.0.0.1") as client:
                    response = client.put("/api/mail/settings", json={"enabled": True})
                    self.assertTrue(response.is_success, response.text)
                    deadline = monotonic() + 5
                    while monotonic() < deadline and scans[-1] != ("47", 8):
                        sleep(0.02)
                    self.assertEqual(scans[-1], ("47", 8))
                    self.assertEqual(wait_for_sync(client)["last_imported"], 1)
                    item, = client.get("/api/manuscripts").json()
                    self.assertEqual((item["due_date"], item["keywords"]), ("2030-04-28", "Synthetic term"))
                    with pymupdf.open() as pdf:
                        pdf.new_page().insert_text((72, 72), "Synthetic main PDF")
                        result = client.post(detail_url + "/files",
                                             files={"files": ("fixture.pdf", pdf.tobytes(), "application/pdf")})
                    self.assertTrue(result.is_success, result.text)
                    self.assertFalse(result.json()["awaiting_pdf"])
                    item, = client.get("/api/manuscripts").json()
                    self.assertFalse(item["awaiting_pdf"])

    def test_pdf_success_timeout_and_missing_link(self):
        link = "https://www.editorialmanager.com/example/l.asp?l=fixture-access-token"
        timeout_link = "https://www.editorialmanager.com/example/manuscript.pdf"
        messages = [
            MailItem(3, "Synthetic notice", "<one@journal.example>", PAPER.copy(), link,
                     [{"kind": "submission", "url": link}]),
            MailItem(4, "Synthetic notice", "<two@journal.example>",
                     {**PAPER, "title": "Example timeout", "manuscript_number": "DEMO-456"}, timeout_link,
                     [{"kind": "pdf", "url": timeout_link}]),
            MailItem(5, "Synthetic notice", "<three@journal.example>",
                     {**PAPER, "title": "Example without a link", "manuscript_number": "DEMO-789"}),
        ]
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), "Synthetic main PDF")
            payload = pdf.tobytes()

        with (
            TemporaryDirectory() as directory,
            patch("reviewdesk.mail_subscription.MailSource") as mailbox,
            patch("reviewdesk.mail_subscription.download_pdf", side_effect=[("manuscript.pdf", payload), None]) as download,
        ):
            mailbox.return_value.__enter__.return_value.scan.return_value = MailScan("47", messages, False)
            with TestClient(create_app(directory), base_url="http://127.0.0.1") as client:
                response = client.put("/api/mail/settings", json={**SETTINGS, "password": "fixture-only"})
                self.assertTrue(response.json()["auto_download_pdf"])
                self.assertTrue(client.post("/api/mail/sync").is_success)
                self.assertEqual(wait_for_sync(client)["last_downloaded"], 1)
                records = {item["manuscript_number"]: item for item in client.get("/api/manuscripts").json()}
                pending = {number: item["awaiting_pdf"] for number, item in records.items()}
                self.assertEqual(pending, {"DEMO-123": False, "DEMO-456": True, "DEMO-789": True})
                self.assertEqual([call.args for call in download.call_args_list], [(link, []), (timeout_link, [])])
                for number, target in (("DEMO-123", link), ("DEMO-456", timeout_link)):
                    detail_url = "/api/manuscripts/" + records[number]["id"]
                    detail = client.get(detail_url)
                    self.assertNotIn("fixture-access-token", detail.text)
                    manual, = detail.json()["review_links"]
                    self.assertEqual(manual["host"], "www.editorialmanager.com")
                    response = client.get(f"{detail_url}/review-links/{manual['id']}/open", follow_redirects=False)
                    self.assertEqual(response.status_code, 303)
                    self.assertEqual(response.headers["location"], target)
                    self.assertEqual(response.headers["referrer-policy"], "no-referrer")
            self.assertNotIn(b"fixture-access-token", Path(directory, "workflow.sqlite3").read_bytes())

    def test_pasted_links_are_available_after_restart_and_remain_scoped(self):
        signed = "https://www.editorialmanager.com/fixture/l.asp?l=fixture-access-token"
        portal = "https://review.journal.example/reviewer/login"
        notice = (f"Manuscript ID: DEMO-321\nTitle: Browser handoff fixture\n"
                  f"[View Submission]({signed})\n[Reviewer Login]({portal})")
        with TemporaryDirectory() as directory:
            with TestClient(create_app(directory), base_url="http://127.0.0.1") as client:
                added = client.post("/api/manuscripts", data={"notification_text": notice})
                self.assertTrue(added.is_success, added.text)
                self.assertTrue(added.json()["awaiting_pdf"])
                details = "/api/manuscripts/" + added.json()["id"]
                self.assertNotIn("fixture-access-token", added.text)
                self.assertTrue(client.get("/api/manuscripts").json()[0]["awaiting_pdf"])
            with TestClient(create_app(directory), base_url="http://127.0.0.1") as client:
                targets = {"submission": signed, "portal": portal}
                links = client.get(details).json()["review_links"]
                self.assertEqual({item["kind"] for item in links}, set(targets))
                for item in links:
                    path = "/review-links/" + item["id"] + "/open"
                    response = client.get(details + path, follow_redirects=False)
                    self.assertEqual(response.headers["location"], targets[item["kind"]])
                    self.assertEqual(client.get("/api/manuscripts/missing" + path, follow_redirects=False).status_code, 404)


if __name__ == "__main__":
    unittest.main()
