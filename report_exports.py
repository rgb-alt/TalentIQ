"""In-memory report generation and SMTP delivery for TalentIQ."""

import html
import io
import re
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from typing import Any, Mapping

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


_EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE_PATTERN = re.compile(
    r"(?<!\w)(?:\+\d{1,3}[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]\d{3}[ .-]\d{4}(?!\w)"
)
_EMAIL_ADDRESS_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_SCORE_LABELS = (
    ("career_readiness", "Career Readiness"),
    ("resume", "Resume"),
    ("ats", "ATS"),
    ("linkedin", "LinkedIn"),
    ("portfolio", "Portfolio"),
    ("interview_readiness", "Interview Readiness"),
)


def redact_sensitive_text(text: str) -> str:
    """Redact common contact details from generated report text."""
    text = _EMAIL_PATTERN.sub("[redacted email]", text)
    return _PHONE_PATTERN.sub("[redacted phone]", text)


def redact_report(value: Any) -> Any:
    """Return a recursively redacted copy of structured report data."""
    if isinstance(value, str):
        return redact_sensitive_text(value)
    if isinstance(value, dict):
        return {key: redact_report(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_report(item) for item in value]
    return value


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _items(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _score_text(value: Any) -> str:
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 100:
        return f"{value}/100"
    return "Not assessed"


def _bullet_list(values: list[str], fallback: str = "Not assessed from supplied information.") -> str:
    if not values:
        return fallback
    return "\n".join(f"- {value}" for value in values)


def _build_sections(report: dict[str, Any], tool_name: str) -> list[tuple[str, str]]:
    scores = report.get("scores", {})
    rationales = report.get("score_rationales", {})
    if not isinstance(scores, dict):
        scores = {}
    if not isinstance(rationales, dict):
        rationales = {}

    score_lines = []
    for key, label in _SCORE_LABELS:
        line = f"- **{label}:** {_score_text(scores.get(key))}"
        rationale = _text(rationales.get(key))
        if rationale:
            line += f" — {rationale}"
        score_lines.append(line)

    job_match = report.get("job_match", {})
    if not isinstance(job_match, dict):
        job_match = {}
    match_score = _score_text(job_match.get("match_percentage"))
    job_match_lines = [f"**Match Percentage:** {match_score}"]
    missing_skills = _items(job_match.get("missing_skills"))
    recommendations = _items(job_match.get("recommendations"))
    job_match_lines.extend(
        [
            "",
            "**Missing or under-evidenced skills**",
            _bullet_list(missing_skills),
            "",
            "**Recommendations and rationale**",
            _bullet_list(recommendations),
        ]
    )

    roadmap = report.get("career_roadmap", {})
    if not isinstance(roadmap, dict):
        roadmap = {}
    roadmap_lines = []
    for key, label in (
        ("short_term", "Short-Term"),
        ("mid_term", "Mid-Term"),
        ("long_term", "Long-Term"),
    ):
        roadmap_lines.extend([f"**{label}**", _text(roadmap.get(key)) or "Not assessed."])

    action_plan = report.get("action_plan", {})
    if not isinstance(action_plan, dict):
        action_plan = {}
    action_lines = []
    for key, label in (
        ("immediate", "Immediate Actions"),
        ("30_day", "30-Day Plan"),
        ("60_day", "60-Day Plan"),
        ("90_day", "90-Day Plan"),
    ):
        action_lines.extend(
            [f"**{label}**", _bullet_list(_items(action_plan.get(key)), "No actions provided.")]
        )

    recommendation_lines = []
    certifications = _items(report.get("recommended_certifications"))
    projects = _items(report.get("recommended_projects"))
    recommendation_lines.extend(
        [
            "**Recommended Certifications**",
            _bullet_list(certifications),
            "",
            "**Recommended Projects**",
            _bullet_list(projects),
        ]
    )
    elevator_pitch = _text(report.get("elevator_pitch"))
    if elevator_pitch:
        recommendation_lines.extend(["", "**Elevator Pitch**", elevator_pitch])

    analyses = report.get("analyses", {})
    if not isinstance(analyses, dict):
        analyses = {}

    sections = [
        ("Executive Summary", _text(report.get("executive_summary")) or "Not assessed from supplied information."),
        ("Scores Dashboard", "\n".join(score_lines)),
        ("Key Strengths", _bullet_list(_items(report.get("key_strengths")))),
        (
            "Resume Enhancement Recommendations"
            if tool_name == "Resume Enhancer"
            else "Areas for Improvement",
            _bullet_list(_items(report.get("areas_for_improvement"))),
        ),
        ("Recruiter Feedback", _text(report.get("recruiter_feedback")) or "Not assessed from supplied information."),
        ("Resume Analysis", _text(analyses.get("resume")) or "Not assessed from supplied information."),
        ("ATS Analysis", _text(analyses.get("ats")) or "Not assessed from supplied information."),
        ("LinkedIn Review", _text(analyses.get("linkedin")) or "Not assessed from supplied information."),
        ("GitHub Portfolio Review", _text(analyses.get("portfolio")) or "Not assessed from supplied information."),
        ("Job Match Analysis", "\n".join(job_match_lines)),
        ("Interview Evaluation", _text(analyses.get("interview")) or "Not assessed from supplied information."),
        ("Personal Branding Analysis", _text(analyses.get("personal_brand")) or "Not assessed from supplied information."),
        ("Career Roadmap", "\n".join(roadmap_lines)),
        ("Recommendations", "\n".join(recommendation_lines)),
        ("Action Plan", "\n".join(action_lines)),
    ]
    focused_deliverable = _text(report.get("focused_deliverable"))
    if focused_deliverable:
        heading = "Enhanced Resume" if tool_name == "Resume Enhancer" else "Focused Deliverable"
        sections.insert(-1, (heading, focused_deliverable))
    return sections


def _generated_at_text(generated_at: datetime | str | None) -> str:
    if isinstance(generated_at, datetime):
        if generated_at.tzinfo is not None:
            generated_at = generated_at.astimezone()
        return generated_at.strftime("%Y-%m-%d %H:%M %Z").strip()
    if isinstance(generated_at, str) and generated_at.strip():
        return generated_at.strip()
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z").strip()


def build_report_markdown(
    report: dict[str, Any],
    tool_name: str,
    generated_at: datetime | str | None = None,
) -> str:
    report = redact_report(report)
    scores = report.get("scores", {})
    if not isinstance(scores, dict):
        scores = {}
    overall_score = _score_text(scores.get("career_readiness"))
    lines = [
        "# TalentIQ Career Assessment Report",
        f"**Assessment:** {tool_name}",
        f"**Date Generated:** {_generated_at_text(generated_at)}",
        f"**Overall Career Readiness Score:** {overall_score}",
        "",
    ]
    for heading, content in _build_sections(report, tool_name):
        lines.extend([f"## {heading}", "", content, ""])
    return "\n".join(lines).rstrip() + "\n"


def _score_values(report: dict[str, Any]) -> list[tuple[str, Any]]:
    scores = report.get("scores", {})
    if not isinstance(scores, dict):
        scores = {}
    values = [(label, scores.get(key)) for key, label in _SCORE_LABELS]
    job_match = report.get("job_match", {})
    if isinstance(job_match, dict):
        values.append(("Job Match", job_match.get("match_percentage")))
    return values


def _pdf_markup(text: str) -> str:
    escaped = html.escape(text, quote=False)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<font name='Courier'>\1</font>", escaped)
    return escaped


def _pdf_score_chart(report: dict[str, Any]) -> Drawing | None:
    values = [
        (label, score)
        for label, score in _score_values(report)
        if isinstance(score, int) and not isinstance(score, bool) and 0 <= score <= 100
    ]
    if not values:
        return None
    row_height = 7 * mm
    width = 170 * mm
    drawing = Drawing(width, row_height * len(values))
    bar_start = 58 * mm
    bar_width = 92 * mm
    for index, (label, score) in enumerate(values):
        y = drawing.height - (index + 1) * row_height + 2 * mm
        drawing.add(String(0, y, label, fontName="Helvetica", fontSize=8, fillColor=colors.HexColor("#17243a")))
        drawing.add(
            Rect(
                bar_start,
                y - 1,
                bar_width,
                4 * mm,
                fillColor=colors.HexColor("#e2e8f0"),
                strokeColor=None,
            )
        )
        drawing.add(
            Rect(
                bar_start,
                y - 1,
                bar_width * score / 100,
                4 * mm,
                fillColor=colors.HexColor("#087e8b"),
                strokeColor=None,
            )
        )
        drawing.add(
            String(
                bar_start + bar_width + 4,
                y,
                f"{score}/100",
                fontName="Helvetica-Bold",
                fontSize=8,
                fillColor=colors.HexColor("#17243a"),
            )
        )
    return drawing


def _draw_pdf_page(canvas: Any, document: Any) -> None:
    page_width, page_height = A4
    canvas.saveState()
    canvas.setFillColor(colors.HexColor("#087e8b"))
    canvas.rect(0, page_height - 18 * mm, page_width, 18 * mm, fill=1, stroke=0)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 12)
    canvas.drawString(18 * mm, page_height - 12 * mm, "TalentIQ")
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(page_width - 18 * mm, page_height - 12 * mm, "Career Assessment Report")
    canvas.setStrokeColor(colors.HexColor("#dce8ee"))
    canvas.line(18 * mm, 16 * mm, page_width - 18 * mm, 16 * mm)
    canvas.setFillColor(colors.HexColor("#64748b"))
    canvas.drawRightString(page_width - 18 * mm, 10 * mm, f"Page {document.page}")
    canvas.restoreState()


def build_report_pdf(
    report: dict[str, Any],
    tool_name: str,
    generated_at: datetime | str | None = None,
) -> bytes:
    report = redact_report(report)
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=26 * mm,
        bottomMargin=22 * mm,
        title="TalentIQ Career Assessment Report",
        author="TalentIQ",
    )
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="TalentIQTitle",
            parent=styles["Title"],
            textColor=colors.HexColor("#075e68"),
            fontName="Helvetica-Bold",
            fontSize=22,
            leading=27,
            spaceAfter=6,
        )
    )
    styles.add(
        ParagraphStyle(
            name="TalentIQHeading",
            parent=styles["Heading2"],
            textColor=colors.HexColor("#075e68"),
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            spaceBefore=10,
            spaceAfter=5,
            keepWithNext=True,
        )
    )
    styles.add(
        ParagraphStyle(
            name="TalentIQBody",
            parent=styles["BodyText"],
            fontName="Helvetica",
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#243247"),
            spaceAfter=4,
        )
    )
    styles.add(
        ParagraphStyle(
            name="TalentIQBullet",
            parent=styles["TalentIQBody"],
            leftIndent=12,
            firstLineIndent=-8,
            spaceAfter=3,
        )
    )
    story = [
        Paragraph("Career Assessment Report", styles["TalentIQTitle"]),
        Paragraph(f"Assessment: {html.escape(tool_name)}", styles["TalentIQBody"]),
        Paragraph(f"Date Generated: {html.escape(_generated_at_text(generated_at))}", styles["TalentIQBody"]),
        Spacer(1, 5),
    ]
    scores = report.get("scores", {})
    if not isinstance(scores, dict):
        scores = {}
    overall_score = _score_text(scores.get("career_readiness"))
    overall = Table(
        [[
            Paragraph("<b>Overall Career Readiness Score</b>", styles["TalentIQBody"]),
            Paragraph(f"<b><font size='16'>{html.escape(overall_score)}</font></b>", styles["TalentIQBody"]),
        ]],
        colWidths=[112 * mm, 55 * mm],
    )
    overall.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#e8f5f2")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#b8d9d4")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.extend([overall, Spacer(1, 10), Paragraph("Scores Dashboard", styles["TalentIQHeading"])])

    cards = []
    for key, label in _SCORE_LABELS:
        cards.append(
            Paragraph(
                f"<b>{html.escape(label)}</b><br/><font size='12'>{html.escape(_score_text(scores.get(key)))}</font>",
                styles["TalentIQBody"],
            )
        )
    card_table = Table([cards[:3], cards[3:6]], colWidths=[56 * mm, 56 * mm, 56 * mm])
    card_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f1f6fb")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#dce8ee")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#dce8ee")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.extend([card_table, Spacer(1, 8)])
    chart = _pdf_score_chart(report)
    if chart is not None:
        story.extend([Paragraph("Score Visualization", styles["TalentIQHeading"]), chart, Spacer(1, 5)])

    for heading, content in _build_sections(report, tool_name):
        story.append(Paragraph(html.escape(heading), styles["TalentIQHeading"]))
        for line in content.splitlines():
            if not line.strip():
                story.append(Spacer(1, 3))
            elif line.startswith("### "):
                story.append(Paragraph(_pdf_markup(line[4:]), styles["Heading3"]))
            elif line.startswith("- "):
                story.append(Paragraph(f"&bull; {_pdf_markup(line[2:])}", styles["TalentIQBullet"]))
            else:
                story.append(Paragraph(_pdf_markup(line), styles["TalentIQBody"]))

    document.build(story, onFirstPage=_draw_pdf_page, onLaterPages=_draw_pdf_page)
    return buffer.getvalue()


def _add_docx_runs(paragraph: Any, text: str) -> None:
    parts = re.split(r"(\*\*.*?\*\*|`.*?`)", text)
    for part in parts:
        if part.startswith("**") and part.endswith("**") and len(part) >= 4:
            paragraph.add_run(part[2:-2]).bold = True
        elif part.startswith("`") and part.endswith("`") and len(part) >= 2:
            run = paragraph.add_run(part[1:-1])
            run.font.name = "Courier New"
        else:
            paragraph.add_run(part)


def build_report_docx(
    report: dict[str, Any],
    tool_name: str,
    generated_at: datetime | str | None = None,
) -> bytes:
    report = redact_report(report)
    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.7)
    section.left_margin = Inches(0.8)
    section.right_margin = Inches(0.8)

    header = section.header.paragraphs[0]
    header.text = "TalentIQ  |  Career Assessment Report"
    header.runs[0].font.color.rgb = RGBColor(7, 94, 104)
    header.runs[0].font.bold = True
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("Generated for your use").font.color.rgb = RGBColor(100, 116, 139)

    normal_style = document.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10)
    document.core_properties.title = "TalentIQ Career Assessment Report"
    document.core_properties.author = "TalentIQ"

    title = document.add_heading("Career Assessment Report", 0)
    title.runs[0].font.color.rgb = RGBColor(7, 94, 104)
    document.add_paragraph(f"Assessment: {tool_name}")
    document.add_paragraph(f"Date Generated: {_generated_at_text(generated_at)}")

    scores = report.get("scores", {})
    if not isinstance(scores, dict):
        scores = {}
    overall = document.add_paragraph()
    overall.add_run("Overall Career Readiness Score: ").bold = True
    overall.add_run(_score_text(scores.get("career_readiness")))

    document.add_heading("Scores Dashboard", level=1)
    score_table = document.add_table(rows=2, cols=3)
    score_table.style = "Light Shading Accent 1"
    for index, (key, label) in enumerate(_SCORE_LABELS):
        cell = score_table.cell(index // 3, index % 3)
        cell.text = f"{label}\n{_score_text(scores.get(key))}"
        for paragraph in cell.paragraphs:
            if paragraph.runs:
                paragraph.runs[0].bold = True

    for heading, content in _build_sections(report, tool_name):
        document.add_heading(heading, level=1)
        for line in content.splitlines():
            if not line.strip():
                continue
            if line.startswith("### "):
                document.add_heading(line[4:], level=2)
            elif line.startswith("- "):
                paragraph = document.add_paragraph(style="List Bullet")
                _add_docx_runs(paragraph, line[2:])
            else:
                paragraph = document.add_paragraph()
                _add_docx_runs(paragraph, line)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_report_email_body(report: dict[str, Any]) -> str:
    report = redact_report(report)
    scores = report.get("scores", {})
    if not isinstance(scores, dict):
        scores = {}
    analyses = report.get("analyses", {})
    if not isinstance(analyses, dict):
        analyses = {}
    roadmap = report.get("career_roadmap", {})
    if not isinstance(roadmap, dict):
        roadmap = {}
    plan = report.get("action_plan", {})
    if not isinstance(plan, dict):
        plan = {}
    included = []
    for label, key in (
        ("Resume Review", "resume"),
        ("ATS Analysis", "ats"),
        ("LinkedIn Evaluation", "linkedin"),
        ("Portfolio Review", "portfolio"),
        ("Interview Evaluation", "interview"),
    ):
        if _text(analyses.get(key)):
            included.append(label)
    if any(_text(roadmap.get(key)) for key in ("short_term", "mid_term", "long_term")):
        included.append("Career Roadmap")
    if (
        _items(report.get("recommended_certifications"))
        or _items(report.get("recommended_projects"))
        or _items(report.get("areas_for_improvement"))
        or any(_items(plan.get(key)) for key in ("immediate", "30_day", "60_day", "90_day"))
    ):
        included.append("Personalized Recommendations")
    if not included:
        included.append("Career Assessment")

    executive_summary = (
        _text(report.get("executive_summary"))
        or "No executive summary was provided for this assessment."
    )
    lines = [
        "Hello,",
        "",
        "Your TalentIQ Career Assessment Report is ready.",
        "",
        "Summary:",
        executive_summary,
        "",
        "Included:",
        *(f"- {item}" for item in included),
        "",
        f"Overall Career Readiness Score: {_score_text(scores.get('career_readiness'))}",
        "",
        "Action Plan:",
    ]
    for key, label in (
        ("immediate", "Immediate Actions"),
        ("30_day", "30-Day Plan"),
        ("60_day", "60-Day Plan"),
        ("90_day", "90-Day Plan"),
    ):
        lines.append(label + ":")
        lines.extend(f"- {item}" for item in _items(plan.get(key)))
        if not _items(plan.get(key)):
            lines.append("- Not assessed from supplied information.")
    lines.extend(["", "Please find the detailed PDF report attached.", "", "Best Regards,", "TalentIQ"])
    return "\n".join(lines)


def send_smtp_report(
    settings: Mapping[str, Any],
    recipient: str,
    pdf_data: bytes,
    body: str,
    *,
    consent: bool,
) -> None:
    if not consent:
        raise ValueError("Explicit email consent is required before sending.")
    recipient = recipient.strip()
    if not _EMAIL_ADDRESS_PATTERN.fullmatch(recipient):
        raise ValueError("Enter a valid email address.")
    host = str(settings.get("host", "")).strip()
    sender = str(settings.get("from_email", "")).strip()
    port = int(settings.get("port", 0))
    username = str(settings.get("username", "")).strip()
    password = str(settings.get("password", ""))
    use_ssl = bool(settings.get("use_ssl", False))
    if not host or not sender or not 1 <= port <= 65535:
        raise ValueError("The SMTP host, sender address, or port is invalid.")
    if "\n" in sender or "\r" in sender:
        raise ValueError("The configured sender address is invalid.")
    if bool(username) != bool(password):
        raise ValueError("Configure both SMTP_USERNAME and SMTP_PASSWORD, or leave both blank.")

    message = EmailMessage()
    message["Subject"] = "Your TalentIQ Career Assessment Report"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(redact_sensitive_text(body))
    message.add_attachment(
        pdf_data,
        maintype="application",
        subtype="pdf",
        filename="talentiq-career-assessment-report.pdf",
    )

    context = ssl.create_default_context()
    if use_ssl:
        with smtplib.SMTP_SSL(host, port, timeout=20, context=context) as server:
            if username:
                server.login(username, password)
            server.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            if username:
                server.login(username, password)
            server.send_message(message)
