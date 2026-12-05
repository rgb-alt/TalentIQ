import io
import unittest
from unittest.mock import patch

from docx import Document
from pypdf import PdfReader

from report_exports import (
    build_report_docx,
    build_report_email_body,
    build_report_markdown,
    build_report_pdf,
    send_smtp_report,
)


def sample_report():
    return {
        "executive_summary": (
            "Evidence shows strong delivery. Reach me at candidate@example.com "
            "or +1 (415) 555-0101."
        ),
        "scores": {
            "career_readiness": 78,
            "resume": 80,
            "ats": 70,
            "linkedin": None,
            "portfolio": 60,
            "interview_readiness": 75,
        },
        "score_rationales": {"career_readiness": "Strong evidence across supplied materials."},
        "key_strengths": ["Delivered a measurable project."],
        "areas_for_improvement": ["Add more outcome metrics."],
        "recruiter_feedback": "Evidence: clear ownership. Suggestion: quantify impact.",
        "analyses": {
            "resume": "Evidence: concise experience.",
            "ats": "Suggestion: align role keywords with demonstrated skills.",
            "linkedin": "",
            "portfolio": "",
            "interview": "",
            "personal_brand": "",
        },
        "job_match": {
            "match_percentage": 72,
            "missing_skills": ["Cloud deployment"],
            "recommendations": ["Add a deployment project to demonstrate the skill gap."],
        },
        "career_roadmap": {
            "short_term": "Update achievement bullets.",
            "mid_term": "Build a deployment project.",
            "long_term": "Target senior roles.",
        },
        "recommended_certifications": ["Cloud fundamentals"],
        "recommended_projects": ["Deploy a small service."],
        "elevator_pitch": "I build reliable software.",
        "action_plan": {
            "immediate": ["Update resume metrics."],
            "30_day": ["Complete project outline."],
            "60_day": ["Publish deployment project."],
            "90_day": ["Review target roles."],
        },
        "focused_deliverable": "",
    }


class ReportExportTests(unittest.TestCase):
    def test_markdown_contains_required_sections_and_redacts_contact_details(self):
        markdown = build_report_markdown(
            sample_report(),
            "Full Career Readiness Assessment",
            "2026-12-05 10:00",
        )

        self.assertIn("Overall Career Readiness Score:** 78/100", markdown)
        self.assertIn("## ATS Analysis", markdown)
        self.assertIn("## Action Plan", markdown)
        self.assertNotIn("candidate@example.com", markdown)
        self.assertIn("[redacted email]", markdown)
        self.assertNotIn("+1 (415) 555-0101", markdown)
        self.assertIn("[redacted phone]", markdown)

    def test_resume_enhancer_exports_rewrite_and_recommendations(self):
        report = sample_report()
        report["focused_deliverable"] = "# Candidate Resume\n\nEvidence-based draft."

        markdown = build_report_markdown(report, "Resume Enhancer", "2026-12-05")

        self.assertIn("## Enhanced Resume", markdown)
        self.assertIn("## Resume Enhancement Recommendations", markdown)
        self.assertIn("Evidence-based draft.", markdown)

    def test_email_includes_resume_recommendations_without_other_recommendation_lists(self):
        report = sample_report()
        report["recommended_certifications"] = []
        report["recommended_projects"] = []
        report["action_plan"] = {
            "immediate": [],
            "30_day": [],
            "60_day": [],
            "90_day": [],
        }

        body = build_report_email_body(report)

        self.assertIn("Personalized Recommendations", body)

    def test_pdf_and_docx_are_generated_in_memory(self):
        report = sample_report()

        pdf = build_report_pdf(report, "Full Career Readiness Assessment", "2026-12-05")
        docx = build_report_docx(report, "Full Career Readiness Assessment", "2026-12-05")

        reader = PdfReader(io.BytesIO(pdf))
        pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
        document = Document(io.BytesIO(docx))
        docx_text = "\n".join(paragraph.text for paragraph in document.paragraphs)

        self.assertIn("Overall Career Readiness Score", pdf_text)
        self.assertIn("Score Visualization", pdf_text)
        self.assertIn("ATS Analysis", pdf_text)
        self.assertIn("2026-12-05", pdf_text)
        self.assertIn("Overall Career Readiness Score", docx_text)
        self.assertIn("Action Plan", docx_text)
        self.assertEqual(len(document.tables[0].rows), 2)

    def test_email_body_includes_score_and_action_plan_without_contact_details(self):
        body = build_report_email_body(sample_report())

        self.assertIn("Overall Career Readiness Score: 78/100", body)
        self.assertIn("Immediate Actions:", body)
        self.assertIn("Update resume metrics.", body)
        self.assertIn("Resume Review", body)
        self.assertNotIn("LinkedIn Evaluation", body)
        self.assertNotIn("candidate@example.com", body)

    @patch("report_exports.smtplib.SMTP")
    def test_smtp_delivery_attaches_pdf_and_uses_starttls(self, smtp_factory):
        server = smtp_factory.return_value.__enter__.return_value
        send_smtp_report(
            {
                "host": "smtp.example.com",
                "port": 587,
                "from_email": "reports@example.com",
                "username": "sender",
                "password": "secret",
                "use_ssl": False,
            },
            "recipient@example.com",
            b"%PDF-1.4 test",
            "Career score: 78/100",
            consent=True,
        )

        server.starttls.assert_called_once()
        message = server.send_message.call_args.args[0]
        self.assertEqual(message["Subject"], "Your TalentIQ Career Assessment Report")
        self.assertEqual(message["To"], "recipient@example.com")
        attachment = list(message.iter_attachments())[0]
        self.assertEqual(attachment.get_filename(), "talentiq-career-assessment-report.pdf")
        self.assertEqual(attachment.get_payload(decode=True), b"%PDF-1.4 test")

    @patch("report_exports.smtplib.SMTP")
    def test_smtp_delivery_requires_explicit_opt_in(self, smtp_factory):
        with self.assertRaisesRegex(ValueError, "consent"):
            send_smtp_report({}, "recipient@example.com", b"", "", consent=False)

        smtp_factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
