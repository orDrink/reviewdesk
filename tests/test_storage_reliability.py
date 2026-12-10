"""Regression checks for partial imports and repeatable workflow persistence."""

from email.message import EmailMessage
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
import pymupdf

from reviewdesk.state import WorkflowState
from reviewdesk.storage import Storage
from reviewdesk.storage_imports import collect_uploads, pasted_notification


def make_pdf(*, locked=False):
    with pymupdf.open() as document:
        document.new_page()
        if locked:
            return document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                                    user_pw="synthetic-password", owner_pw="synthetic-owner")
        return document.tobytes()


class StorageReliabilityTest(unittest.TestCase):
    def test_article_html_is_readable_and_word_owner_is_not_an_author(self):
        article = b"""<html><head>
          <meta name="citation_title" content="Synthetic article">
          <meta name="citation_author" content="Fictional Author">
          </head><body><h1>Synthetic article</h1><p>Paper observations.</p></body></html>"""
        invitation = b"""<html><body><p>Manuscript Title: Synthetic invitation</p>
          <p>Review due: 2032-08-13</p></body></html>"""
        document = Document()
        document.core_properties.author = "Device Owner"
        document.add_paragraph("A synthetic paragraph.")
        buffer = BytesIO()
        document.save(buffer)

        paper, notice, word = collect_uploads([
            ("article.html", article), ("invitation.html", invitation), ("paper.docx", buffer.getvalue()),
        ])
        self.assertEqual(paper.kind, "document")
        self.assertEqual(paper.metadata["authors"], "Fictional Author")
        self.assertIn("Paper observations.", paper.pages[0][1])
        self.assertEqual(notice.kind, "invitation")
        self.assertEqual(notice.metadata["due_date"], "2032-08-13")
        self.assertNotIn("authors", word.metadata)

    def test_uploads_capture_named_links_from_html_and_email_alternatives(self):
        portal = "https://review.journal.example/login"
        pdf = "https://files.journal.example/main.pdf"
        notification = EmailMessage()
        notification["Subject"] = "Synthetic invitation"
        notification.set_content("Manuscript title: Synthetic invitation")
        notification.add_alternative(f'<p><a href="{pdf}">Download PDF</a></p>', subtype="html")
        html = f'<p><a href="{portal}">Reviewer Login</a></p>'.encode()
        with TemporaryDirectory() as directory:
            storage = Storage(directory)
            record = storage.create_manuscript(uploads=[("notification.eml", notification.as_bytes())])
            manuscript_id = record["id"]
            record = storage.add_uploads(manuscript_id, [("invitation.html", html)])
            links = {link["kind"]: storage.review_link(manuscript_id, link["id"]) for link in record["review_links"]}
        self.assertEqual(links, {"pdf": pdf, "portal": portal})

    def test_inaccessible_pdfs_stay_pending_and_can_be_replaced(self):
        with TemporaryDirectory() as directory:
            storage = Storage(directory)
            notice = pasted_notification("Manuscript Title: Synthetic notice awaiting a PDF\n")
            manuscript = storage.create_manuscript(uploads=[notice])
            manuscript_id = manuscript["id"]
            self.assertTrue(manuscript["awaiting_pdf"])

            locked_bytes = make_pdf(locked=True)
            manuscript = storage.add_uploads(manuscript_id, [
                ("locked.pdf", locked_bytes), ("damaged.pdf", b"An incomplete PDF placeholder"),
            ])
            files = {file["name"]: file for file in manuscript["files"]}
            self.assertEqual(files["locked.pdf"]["page_count"], 0)
            self.assertEqual(files["damaged.pdf"]["page_count"], 0)
            self.assertEqual(storage.file_path(files["locked.pdf"]).read_bytes(), locked_bytes)
            self.assertTrue(manuscript["awaiting_pdf"])
            self.assertTrue(storage.list_manuscripts()[0]["awaiting_pdf"])
            self.assertTrue(storage.mail_pdf_needed(manuscript_id))

            with storage._connect(write=True) as db:
                db.execute("UPDATE files SET page_count = 1 WHERE id = ?", (files["locked.pdf"]["id"],))
            upgraded = Storage(directory)
            self.assertEqual(upgraded.get_file(files["locked.pdf"]["id"])["page_count"], 0)
            self.assertTrue(upgraded.add_mail_pdf(manuscript_id, "unlocked.pdf", make_pdf()))
            self.assertFalse(upgraded.get_manuscript(manuscript_id)["awaiting_pdf"])
            self.assertFalse(upgraded.list_manuscripts()[0]["awaiting_pdf"])
            self.assertFalse(upgraded.mail_pdf_needed(manuscript_id))

    def test_compensation_keeps_reused_annotations(self):
        with TemporaryDirectory() as directory:
            storage = Storage(directory)
            manuscript = storage.create_manuscript(uploads=[("synthetic.pdf", make_pdf())])
            manuscript_id = manuscript["id"]
            original = {"file_id": manuscript["files"][0]["id"], "page": 1,
                        "source": "ai", "quote": "Original quote", "comment": "Original finding"}
            existing = storage.add_annotations(manuscript_id, [original])[0]
            newly_inserted = storage.add_annotations(
                manuscript_id, [original, {**original, "comment": "New finding"}], inserted_only=True,
            )
            self.assertEqual(len(newly_inserted), 1)
            self.assertNotEqual(newly_inserted[0]["id"], existing["id"])
            inserted_ids = [entry["id"] for entry in newly_inserted]
            storage.delete_annotations(manuscript_id, inserted_ids)
            storage.delete_annotations(manuscript_id, inserted_ids)
            self.assertEqual(storage.get_manuscript(manuscript_id)["annotations"], [existing])

    def test_job_completion_does_not_repeat_or_reverse_cancellation(self):
        with TemporaryDirectory() as directory:
            state = WorkflowState(Path(directory))
            job = state.create_job("synthetic-manuscript", "synthetic-file", "translate", "synthetic")
            outputs = [("translation", "English", {"text": "A synthetic translation."})]
            self.assertTrue(state.finish_job(job, outputs, "已完成"))
            self.assertFalse(state.finish_job(job, outputs, "重复"))
            self.assertEqual(len(state.artifacts(job["manuscript_id"])), 1)

            cancelled = state.create_job("synthetic-manuscript", "synthetic-file", "translate", "synthetic")
            state.update_job(cancelled["id"], "cancelled", 0.5, "已取消")
            self.assertFalse(state.finish_job(cancelled, outputs, "已完成"))
            self.assertEqual(state.job(cancelled["id"])["state"], "cancelled")
            self.assertEqual(len(state.artifacts(job["manuscript_id"])), 1)


if __name__ == "__main__":
    unittest.main()
