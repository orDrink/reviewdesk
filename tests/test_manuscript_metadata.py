"""Check PDF metadata precedence, editing, and previews on an isolated library."""

from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient
import pymupdf

from reviewdesk.app import create_app


def manuscript_pdf():
    with pymupdf.open() as document:
        cover = document.new_page()
        cover.insert_text((50, 70), "Keywords: Evidence; Reproducibility")
        cover.insert_text((50, 90), "Abstract: This synthetic manuscript compares two controlled measurements.")
        cover.insert_text((50, 110), "The repeated measurements establish the level of agreement.")
        cover.insert_text((50, 130), "Powered by Editorial Manager")
        document.new_page().insert_text((50, 70), "Highlights")
        title_page = document.new_page()
        title_page.insert_text((50, 70), "Authors: Alice Example; Bob Example")
        title_page.insert_text((50, 90), "Affiliations: Example Laboratory, Example University")
        title_page.insert_text((50, 110), "1. Introduction")
        return document.tobytes()


class ManuscriptMetadataTest(unittest.TestCase):
    def test_attach_replaces_notice_fields_and_preview_keeps_manual_edits(self):
        with TemporaryDirectory() as directory, TestClient(create_app(directory), base_url="http://127.0.0.1") as client:
            notice = "Manuscript Title: Synthetic manuscript\nAuthors: Envelope Person\n"
            added = client.post("/api/manuscripts", data={"notification_text": notice})
            self.assertEqual(added.status_code, 201, added.text)
            path = "/api/manuscripts/" + added.json()["id"]
            updated = client.post(path + "/files", files={"files": ("paper.pdf", manuscript_pdf(), "application/pdf")})
            self.assertEqual(updated.status_code, 201, updated.text)
            record = updated.json()
            self.assertIn("Alice Example", record["authors"])
            self.assertNotIn("Envelope Person", record["authors"])
            self.assertIn("Example University", record["affiliations"])
            self.assertEqual(record["keywords"], "Evidence; Reproducibility")
            self.assertIn("level of agreement.", record["abstract"])
            self.assertNotIn("Editorial Manager", record["abstract"])
            self.assertTrue(client.get("/api/manuscripts", params={"q": "Reproducibility"}).json())

            edited = client.patch(path, json={"authors": "Manual Correction"})
            self.assertTrue(edited.is_success, edited.text)
            preview = client.post(path + "/metadata/extract", json={})
            self.assertTrue(preview.is_success, preview.text)
            self.assertIn("Alice Example", preview.json()["fields"]["authors"])
            self.assertIn("paper.pdf", preview.json()["sources"]["abstract"])
            self.assertEqual(client.get(path).json()["authors"], "Manual Correction")


if __name__ == "__main__":
    unittest.main()
