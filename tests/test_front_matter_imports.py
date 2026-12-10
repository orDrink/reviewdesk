import unittest

import pymupdf

from reviewdesk.storage_imports import collect_uploads, extract_metadata, pdf_front_matter


class FrontMatterImportTest(unittest.TestCase):
    def test_cover_and_numbered_title_page_supply_distinct_fields(self):
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((72, 100), (
                "Full Title: A synthetic manuscript\n"
                "Keywords: Term A; Term B; Term C; Term D;\n"
                "  Term E\n"
                "Abstract: This synthetic abstract starts with a complete sentence.\n\n"
                "This second paragraph belongs to the abstract.\n"
                "Powered by Editorial Manager"
            ))
            document.new_page().insert_text((72, 100), "Highlights\nRead this only as a page of highlights.")
            document.new_page().insert_text((72, 100), (
                "1 A synthetic manuscript\n"
                "2 with a manuscript title page\n"
                "3 A. First1,2, B. Second1,2*, C. Third1, D. Fourth3\n"
                "4 1 Example Lab of Sample University, City, Country\n"
                "5 2 Example Center of Scientific Research\n"
                "6 University, City, Country\n"
                "7 3 School of Samples, Example University, City, Country\n"
                "8 * Corresponding authors: staff@example.test\n"
                "9 ABSTRACT\n"
                "10 This differently wrapped version should not replace the cover abstract.\n"
                "11 Keywords: Duplicate keywords"
            ))
            document.set_metadata({"author": "Export Operator"})
            preview = pdf_front_matter(document)
            item, = collect_uploads([("fixture.pdf", document.tobytes())])

        self.assertEqual(item.metadata, preview)
        self.assertEqual(preview["authors"], "A. First; B. Second; C. Third; D. Fourth")
        self.assertEqual(preview["keywords"], "Term A; Term B; Term C; Term D; Term E")
        self.assertEqual(preview["abstract"], (
            "This synthetic abstract starts with a complete sentence. "
            "This second paragraph belongs to the abstract."
        ))
        self.assertEqual(len(preview["affiliations"].splitlines()), 3)
        self.assertIn("Research University, City, Country", preview["affiliations"])
        self.assertNotIn("staff@", preview["affiliations"])

    def test_explicit_notice_fields_keep_authors_and_omit_message_sender(self):
        metadata = extract_metadata(
            "From: Editorial Office <office@example.test>\n"
            "Authors:\nAlice Example\nBeth Sample\n"
            "Author affiliations: Sample Lab, Demo University\n"
            "Abstract: Background: sample observations are reproducible.\n"
            "Methods: a simulation supplies the reference values.\n"
            "Keywords: sample model; sensitivity\n"
            "Introduction: ordinary manuscript body\n"
            "DOI: 10.4500/reference",
            invitation=True,
        )
        self.assertEqual(metadata["authors"], "Alice Example; Beth Sample")
        self.assertEqual(metadata["affiliations"], "Sample Lab, Demo University")
        self.assertIn("Methods:", metadata["abstract"])
        self.assertEqual(metadata["keywords"], "sample model; sensitivity")
        self.assertNotIn("doi", metadata)

    def test_pdf_metadata_author_is_not_used_when_visible_author_is_absent(self):
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((72, 100), "Anonymous study on measurement properties\nAbstract")
            page.insert_text((72, 145), "This is a sample text for an anonymized study.")
            document.set_metadata({"author": "Export Operator"})
            metadata = pdf_front_matter(document)
        self.assertNotIn("authors", metadata)
        self.assertEqual(metadata["abstract"], "This is a sample text for an anonymized study.")

    def test_ris_keeps_explicit_bibliography_doi(self):
        item, = collect_uploads([("fixture.ris", b"TY  - JOUR\nTI  - Synthetic title\nDO  - 10.4500/fixture\n"
                                 b"KW  - first term\nKW  - second term\nER  - \n")])
        self.assertEqual(item.metadata["doi"], "10.4500/fixture")
        self.assertEqual(item.metadata["keywords"], "first term; second term")


if __name__ == "__main__":
    unittest.main()
