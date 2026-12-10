"""Keep original attachments recoverable and editor comments private in exports."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document
import pymupdf

from reviewdesk.backup import BackupError, create_backup, restore_backup, verify_backup
from reviewdesk.exports import as_docx, as_pdf, author_markdown, calendar_ics
from reviewdesk.state import WorkflowState
from reviewdesk.storage import Storage


class BackupTest(unittest.TestCase):
    def test_workspace_round_trip_keeps_originals_and_both_databases(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            storage = Storage(base / "workspace")
            state = WorkflowState(base / "workspace")
            payload = b"Synthetic supporting material"
            manuscript = storage.create_manuscript({"title": "Synthetic backup"}, [("sample.txt", payload)])
            identifier = manuscript["id"]
            artifact = state.add_artifact(identifier, None, "review", "English", {"markdown": "Test comments"})
            storage.complete_review(identifier, artifact, "Archived synthetic review", None)
            zip_path = base / "snapshot.zip"
            self.assertEqual(create_backup(base / "workspace", zip_path), 1)
            self.assertEqual(verify_backup(zip_path), 1)
            with self.assertRaises(FileExistsError):
                create_backup(base / "workspace", zip_path)

            restore_path = base / "restore"
            self.assertEqual(restore_backup(zip_path, restore_path), 1)
            restored = Storage(restore_path)
            paper = restored.get_manuscript(identifier)
            self.assertTrue(paper["final_review"])
            self.assertEqual(restored.file_path(paper["files"][0]).read_bytes(), payload)
            self.assertEqual(WorkflowState(restore_path).artifact(artifact["id"])["data"]["markdown"], "Test comments")
            with self.assertRaises(BackupError):
                restore_backup(zip_path, restore_path)

    def test_missing_or_modified_file_never_yields_a_valid_backup(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            storage = Storage(base / "workspace")
            WorkflowState(base / "workspace")
            paper = storage.create_manuscript({"title": "Synthetic backup"}, [("sample.txt", b"Expected word")])
            correct = base / "correct.zip"
            create_backup(base / "workspace", correct)
            invalid = base / "invalid.zip"
            with ZipFile(correct) as original, ZipFile(invalid, "w") as modified:
                for name in original.namelist():
                    data = original.read(name)
                    modified.writestr(name, b"Tampered word" if name.startswith("originals/") else data)
            with self.assertRaises(BackupError):
                verify_backup(invalid)
            with self.assertRaises(BackupError):
                restore_backup(invalid, base / "bad-restore")
            self.assertFalse((base / "bad-restore").exists())
            storage.file_path(paper["files"][0]).unlink()
            with self.assertRaises(BackupError):
                create_backup(base / "workspace", base / "missing.zip")
            self.assertFalse((base / "missing.zip").exists())


class ExportBoundaryTest(unittest.TestCase):
    def test_author_export_excludes_pasted_editor_opinions(self):
        source = """# Author-facing review
Public main comment.

**给编辑的保密意见：** Private inline text.
Private rationale below it.
### Private subheading
Private continued.

## Comments for Authors
Public follow-up.

Confidential comments to the editor
-----------------------------------
Private underlined section.

Comments to the authors:
Public closing.

Recommendation: Major revision
Private decision rationale.
"""
        visible = author_markdown(source)
        self.assertNotIn("Private", visible)
        self.assertNotIn("Major revision", visible)
        self.assertIn("Public main comment.", visible)
        self.assertIn("Public follow-up.", visible)
        self.assertIn("Public closing.", visible)

    def test_pdf_and_word_exports_receive_only_the_author_text(self):
        visible = author_markdown("Public remarks\n\n编辑意见：Private sentence.\n")
        docx = Document(BytesIO(as_docx(visible)))
        self.assertEqual([paragraph.text for paragraph in docx.paragraphs], ["Public remarks"])
        with pymupdf.open(stream=as_pdf(visible, "Synthetic review"), filetype="pdf") as pdf:
            text = pdf[0].get_text()
            self.assertIn("Public remarks", text)
            self.assertNotIn("Private sentence", text)

    def test_calendar_separates_reply_and_review_deadlines(self):
        record = {"id": "demo", "status": "inbox", "title": "Synthetic review", "due_date": "2031-03-02",
                  "reply_due_date": "2031-02-25"}
        calendar = calendar_ics([record])
        self.assertIn("UID:demo@reviewdesk.local", calendar)
        self.assertIn("UID:demo-reply@reviewdesk.local", calendar)
        self.assertIn("邀请回复截止", calendar)
        self.assertEqual(calendar.count("BEGIN:VEVENT"), 2)
        self.assertEqual(calendar_ics([{**record, "due_date": ""}]).count("BEGIN:VEVENT"), 1)
        self.assertNotIn("邀请回复截止", calendar_ics([{**record, "status": "reviewing"}]))
        self.assertNotIn("BEGIN:VEVENT", calendar_ics([{**record, "status": "submitted"}]))


if __name__ == "__main__":
    unittest.main()
