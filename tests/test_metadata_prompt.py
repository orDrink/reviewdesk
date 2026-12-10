"""Synthetic checks for source-grounded manuscript metadata and translation."""

import unittest
from unittest.mock import patch

from reviewdesk import translation, workflow


class NoticeMetadataTest(unittest.TestCase):
    def analyze(self, notice, output):
        with (
            patch.object(workflow, "ChatClient"),
            patch.object(workflow, "_structured", return_value=output),
        ):
            return workflow.analyze_notification(notice, {})

    def test_accepts_labeled_research_fields_and_review_deadline(self):
        passage = "We compared three synthetic configurations. The final run converged."
        notice = "\n".join([
            "To: Example Reviewer <reviewer@localhost.example>",
            "Authors: Alex Rivera; Jamie Park",
            "Author affiliations: Example Materials Laboratory",
            "Keywords: conductivity; synthetic data",
            f"Abstract: {passage}",
            "Submit your review by 20 December 2027.",
            "Related article: 10.3456/faux-article",
        ])
        result = self.analyze(notice, {
            "authors": {"value": "Alex Rivera; Jamie Park", "quote": "Authors: Alex Rivera; Jamie Park"},
            "affiliations": {"value": "Example Materials Laboratory",
                             "quote": "Author affiliations: Example Materials Laboratory"},
            "keywords": {"value": "conductivity; synthetic data", "quote": "Keywords: conductivity; synthetic data"},
            "abstract": {"value": passage, "quote": "Abstract: " + passage},
            "due_date": {"value": "2027-12-20", "quote": "Submit your review by 20 December 2027."},
            "doi": {"value": "10.3456/faux-article", "quote": "Related article: 10.3456/faux-article"},
        })
        self.assertEqual(result["authors"], "Alex Rivera; Jamie Park")
        self.assertEqual(result["affiliations"], "Example Materials Laboratory")
        self.assertEqual(result["keywords"], "conductivity; synthetic data")
        self.assertEqual(result["abstract"], passage)
        self.assertEqual(result["due_date"], "2027-12-20")
        self.assertNotIn("doi", result)

    def test_rejects_the_mail_recipient_and_unrelated_institution(self):
        notice = "\n".join([
            "To: Example Reviewer <reviewer@localhost.example>",
            "Dear Example Reviewer,",
            "Managing Editor: Casey Smith",
            "Institution of the handling editor: Fictional Editorial Office",
            "For your review, please read the full submission.",
        ])
        result = self.analyze(notice, {
            "authors": {"value": "Example Reviewer", "quote": "To: Example Reviewer [email removed]"},
            "affiliations": {"value": "Fictional Editorial Office",
                             "quote": "Institution of the handling editor: Fictional Editorial Office"},
            "abstract": {"value": "please read the full submission", "quote": "please read the full submission"},
        })
        self.assertEqual(result, {})

    def test_keyword_metadata_is_a_fallback_for_front_matter_translation(self):
        reply = {"keywords": {"source": ["Thermal transport", "Invented label"], "translation": ["热输运", "编造术语"]}}
        with (
            patch.object(workflow, "ChatClient"),
            patch.object(workflow, "_structured", return_value=reply),
        ):
            result = translation.front_matter([{"text": "Draft identification data"}],
                                              {"keywords": "Thermal transport; fitted parameters"}, "简体中文", {}, False)
        self.assertEqual(result["keywords"], {"source": ["Thermal transport"], "translation": ["热输运"]})


if __name__ == "__main__":
    unittest.main()
