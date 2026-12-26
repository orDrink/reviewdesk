"""Local import decisions, with synthetic uploads and no external services."""

import unittest
from tempfile import TemporaryDirectory

import pymupdf
from fastapi.testclient import TestClient

from reviewdesk.app import create_app
from reviewdesk.storage import Storage
from reviewdesk.storage_imports import pasted_notification


def pdf(text):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), text)
        return doc.tobytes()


class ImportMatchingTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.storage = Storage(directory.name)
        self.first = pdf("An entirely synthetic report with eleven samples.")
        self.second = pdf("A separate fictional article.")

    def test_renamed_original_is_optional_and_duplicate_only_keeps_history(self):
        record = self.storage.create_manuscript({"title": "My saved title", "status": "submitted"},
                                                [("report.pdf", self.first)])
        incoming = [("renamed.pdf", self.first)]
        preview = self.storage.import_preview({}, incoming)
        self.assertEqual(preview["matches"][0]["reason"], "same_main")
        self.assertEqual(preview["match"]["id"], record["id"])
        self.assertNotIn("sha256", str(preview))
        self.assertEqual(len(self.storage.list_manuscripts()), 1)
        merged = self.storage.create_manuscript({"title": "Do not overwrite"}, incoming, confirmed_match_id=record["id"])
        self.assertEqual(merged["title"], record["title"])
        self.assertEqual(merged["files"], record["files"])
        self.assertEqual(merged["status"], "submitted")
        self.assertEqual(merged["updated_at"], record["updated_at"])
        self.assertEqual(merged["import_skipped"], 1)
        other = self.storage.create_manuscript({}, incoming)
        preview = self.storage.import_preview({}, incoming)
        self.assertIsNone(preview["match"])
        self.assertEqual({row["id"] for row in preview["matches"]}, {record["id"], other["id"]})

    def test_repeated_notice_and_number_can_complete_an_existing_record(self):
        notice = pasted_notification("Manuscript ID: SYN-4102\nJournal: Synthetic Reports\nReview due: 2032-11-23")
        record = self.storage.create_manuscript(uploads=[notice])
        self.assertTrue(record["awaiting_pdf"])
        self.assertEqual(self.storage.import_preview({}, [notice])["matches"][0]["reason"], "same_notice")
        incoming = [("download.pdf", self.first)]
        metadata = {"manuscript_number": "syn-4102", "keywords": "artificial", "due_date": "2032-12-10"}
        preview = self.storage.import_preview(metadata, incoming)
        self.assertEqual(preview["matches"][0]["reason"], "same_reference")
        merged = self.storage.create_manuscript(metadata, incoming, confirmed_match_id=record["id"])
        self.assertFalse(merged["awaiting_pdf"])
        self.assertEqual(merged["due_date"], "2032-11-23")
        self.assertEqual(merged["keywords"], "artificial")
        self.assertEqual(merged["metadata_sources"]["keywords"], "手动填写")
        self.assertEqual(merged["file_count"], 2)

    def test_matching_does_not_depend_on_a_shared_supplement_or_simple_filename(self):
        record = self.storage.create_manuscript(uploads=[("article.pdf", self.first), ("supplement.pdf", self.second)])
        for incoming in ([("article.pdf", self.second)], [("supplement.pdf", self.first)], [("supplement.pdf", self.second)]):
            self.assertEqual(self.storage.import_preview({}, incoming)["matches"], [])
            with self.assertRaisesRegex(ValueError, "不再匹配"):
                self.storage.create_manuscript(uploads=incoming, confirmed_match_id=record["id"])
        self.assertEqual(self.storage.get_manuscript(record["id"])["files"], record["files"])

    def test_confirmation_rechecks_reference_and_journal_at_write_time(self):
        metadata = {"journal": "Synthetic Reports", "manuscript_number": "SYN-234"}
        record = self.storage.create_manuscript(metadata, [("paper.pdf", self.first)])
        incoming = [("renamed.pdf", self.first), ("supplement.pdf", self.second)]
        for changed in ({"journal": "Another Journal"}, {"manuscript_number": "SYN-199"}):
            self.assertEqual(self.storage.import_preview({**metadata, **changed}, incoming)["matches"], [])
        self.assertEqual(self.storage.import_preview(metadata, incoming)["match"]["id"], record["id"])
        self.storage.update_manuscript(record["id"], {"manuscript_number": "SYN-999"})
        with self.assertRaisesRegex(ValueError, "不再匹配"):
            self.storage.create_manuscript(metadata, incoming, confirmed_match_id=record["id"])
        self.assertEqual(self.storage.get_manuscript(record["id"])["files"], record["files"])

    def test_ordinary_multiple_main_uploads_and_exact_duplicates_are_visible(self):
        multiple = self.storage.import_preview({}, [("paper.pdf", self.first), ("paper.pdf", self.second)])
        self.assertIn("分篇导入", "".join(multiple["warnings"]))
        repeated = self.storage.import_preview({}, [("paper.pdf", self.first), ("paper (1).pdf", self.first)])
        self.assertIn("只保留第一份", "".join(repeated["warnings"]))
        record = self.storage.create_manuscript({}, [("paper.pdf", self.first)])
        attached = self.storage.import_preview({}, [("renamed.pdf", self.first)], manuscript_id=record["id"])
        self.assertIn("跳过", "".join(attached["warnings"]))

    def test_api_previews_and_confirms_only_the_selected_existing_record(self):
        with TestClient(create_app(self.storage.data_dir, start_mail=False), base_url="http://127.0.0.1") as client:
            original = client.post("/api/manuscripts", files={"files": ("article.pdf", self.first)}).json()
            files = [("files", ("other-name.pdf", self.first)), ("files", ("supplement.pdf", self.second))]
            preview = client.post("/api/import/preview", files=files).json()
            self.assertEqual(preview["matches"][0]["reason"], "same_main")
            result = client.post("/api/manuscripts", data={"confirmed_match_id": original["id"]}, files=files)
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(result.json()["id"], original["id"])
            self.assertEqual(result.json()["import_skipped"], 1)
            self.assertEqual({item["name"] for item in result.json()["files"]}, {"article.pdf", "supplement.pdf"})
            self.assertEqual(len(self.storage.list_manuscripts()), 1)
