"""Portable exports generated locally from saved review and translation text."""

import os
import re
from datetime import datetime, timezone
from html import escape
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


EDITOR_HEADING = re.compile(
    r"confidential|\bto (?:the )?editor\b|编辑.*(?:保密|意见|专阅)|保密.*编辑|仅供编辑",
    re.I,
)
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
EDITOR_LABEL = re.compile(
    r"^(?:confidential(?:\s+(?:comments?|notes?|remarks?))?(?:\s+(?:to|for)\s+(?:the\s+)?editor)?"
    r"|(?:private|editor[ -]only)\s+(?:comments?|notes?|remarks?)(?:\s+(?:to|for)\s+(?:the\s+)?editor)?"
    r"|(?:comments?|notes?|remarks?)\s+(?:to|for)\s+(?:the\s+)?editor"
    r"|(?:reviewer\s+)?recommendation|decision recommendation|给编辑的(?:保密)?意见|编辑(?:保密|专阅)?意见"
    r"|致编辑(?:的意见)?|仅供编辑(?:参考|阅读|审阅|查看)?|审稿结论|推荐决策|处理建议)\s*(?:[:：]|$)",
    re.I,
)
AUTHOR_LABEL = re.compile(
    r"^(?:(?:comments?|notes?|remarks?)\s+(?:to|for)\s+(?:the\s+)?authors?"
    r"|author\s+comments?|给作者的意见|致作者(?:的意见)?|作者意见)\s*(?:[:：]|$)", re.I,
)
SETEXT_RULE = re.compile(r"^\s{0,3}(?:=+|-{2,})\s*$")


def author_markdown(markdown: str) -> str:
    """Omit explicitly labeled editor sections in drafts and pasted reviews."""
    source = markdown.splitlines()
    lines = []
    skip_level = 0
    skip_underline = False
    for index, line in enumerate(source):
        if skip_underline:
            skip_underline = False
            continue
        heading = HEADING.match(line)
        content = heading[2] if heading else line.strip()
        label = re.sub(r"^(?:(?:>\s*)|(?:[-*+]\s+))+", "", content)
        label = re.sub(r"[*_\x60]+", "", label).strip()
        underlined = not heading and index + 1 < len(source) and SETEXT_RULE.fullmatch(source[index + 1])
        level = len(heading[1]) if heading else 1 if underlined and "=" in source[index + 1] else 2
        if (heading and EDITOR_HEADING.search(content)) or EDITOR_LABEL.match(label):
            skip_level = min(skip_level or level, level)
            skip_underline = bool(underlined)
            continue
        if heading:
            if skip_level and level <= skip_level:
                skip_level = 0
        elif AUTHOR_LABEL.match(label):
            skip_level = 0
        if not skip_level:
            lines.append(line)
    return "\n".join(lines).strip() + "\n"


def content_disposition(filename: str, inline: bool = False) -> str:
    safe_name = re.sub(r'[\\/\x00-\x1f\x7f]', '_', filename)
    fallback = re.sub(r'[^a-zA-Z0-9 ._-]', '_', safe_name)
    return f"{'inline' if inline else 'attachment'}; filename=\"{fallback}\"; filename*=UTF-8''{quote(safe_name, safe='')}"


def artifact_markdown(artifact: dict, manuscript: dict, include_editor: bool) -> str:
    data = artifact["data"]
    if artifact["kind"] in {"review", "report", "final_review"}:
        markdown = data.get("markdown", "")
        return markdown if include_editor else author_markdown(markdown)
    title = " ".join(manuscript["title"].split())
    sections = [f"# {title} — 译文", f"译文语言：{artifact['language']}"]
    front = data.get("front_matter") or {}
    for key, heading in (("title", "题目"), ("keywords", "关键词"), ("abstract", "摘要")):
        item = front.get(key) or {}
        if item.get("translation"):
            translated = item["translation"]
            text = "、".join(translated) if isinstance(translated, list) else translated
            sections.append(f"## {heading}\n\n{text}")
    for page in data.get("pages", []):
        text = page["text"].strip() or "本页无可提取文本。"
        sections.append(f"## 原文第 {page['page']} 页\n\n{text}")
    return "\n\n".join(sections) + "\n"


def markdown_lines(markdown: str):
    for line in markdown.splitlines():
        heading = HEADING.match(line)
        if heading:
            yield min(len(heading[1]), 3), heading[2].strip()
            continue
        line = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda match: match[1] or match[2], line)
        line = re.sub(r"\\([\\`*_{}\[\]<>#|])", r"\1", line)
        yield 0, line.lstrip("> ").strip()


def as_docx(markdown: str) -> bytes:
    document = Document()
    section = document.sections[0]
    section.top_margin = section.bottom_margin = Mm(21)
    section.left_margin = section.right_margin = Mm(25)
    colors_hex = {"Normal": "243748", "Title": "102638", "Heading 1": "185856", "Heading 2": "185856"}
    for name, color in colors_hex.items():
        style = document.styles[name]
        style.font.name = "Calibri"
        style.font.size = Pt({"Title": 23, "Heading 1": 16, "Heading 2": 13}.get(name, 11))
        style.font.color.rgb = RGBColor.from_string(color)
        fonts = style.element.get_or_add_rPr().rFonts
        fonts.set(qn("w:eastAsia"), "微软雅黑")
    for level, line in markdown_lines(markdown):
        if not line:
            continue
        paragraph = document.add_paragraph(style={1: "Title", 2: "Heading 1", 3: "Heading 2"}.get(level, "Normal"))
        run = paragraph.add_run(line)
        run._element.get_or_add_rPr().append(OxmlElement("w:noProof"))
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def _pdf_font() -> str:
    name = "ReviewDesk CJK"
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    windows_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    paths = [os.environ.get("REVIEWDESK_PDF_FONT"), windows_fonts / "msyh.ttc",
             windows_fonts / "simsun.ttc", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"]
    for path in paths:
        if path and Path(path).is_file():
            try:
                pdfmetrics.registerFont(TTFont(name, str(path)))
                return name
            except (ValueError, OSError):
                continue
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    return "STSong-Light"


def as_pdf(markdown: str, title: str) -> bytes:
    font = _pdf_font()
    palette = ["#233849", "#132B3C", "#185856", "#185856"]
    styles = [ParagraphStyle(f"Text{level}", fontName=font, fontSize=size, leading=size * 1.52,
                             textColor=colors.HexColor(palette[level]), alignment=TA_LEFT,
                             keepWithNext=bool(level), wordWrap="CJK", spaceAfter=6,
                             spaceBefore=10 if level >= 2 else 0)
              for level, size in enumerate([10.5, 21, 15, 12])]
    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4, leftMargin=23 * mm, rightMargin=23 * mm,
                                 topMargin=21 * mm, bottomMargin=21 * mm, title=title)
    flowables = [Paragraph(escape(text), styles[level]) if text else Spacer(1, 4)
                 for level, text in markdown_lines(markdown)]

    def footer(canvas, doc):
        canvas.setFont(font, 8)
        canvas.setFillColor(colors.HexColor("#516171"))
        canvas.drawString(doc.leftMargin, 35, "ReviewDesk")
        canvas.drawRightString(A4[0] - doc.rightMargin, 35, str(doc.page))

    document.build(flowables or [Paragraph(" ", styles[0])], onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()


def _ics_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\r", "").replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,")


def _ics_fold(line: str) -> str:
    parts = []
    part = ""
    size = 0
    for char in line:
        length = len(char.encode("utf-8"))
        if size + length > 75:
            parts.append(part)
            part, size = " ", 1
        part += char
        size += length
    return "\r\n".join([*parts, part])


def calendar_ics(manuscripts: list[dict]) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ReviewDesk//Peer Review//ZH", "CALSCALE:GREGORIAN"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for row in manuscripts:
        if row["status"] in {"submitted", "archived"}:
            continue
        description = " · ".join(part for part in (row.get("journal"), row.get("manuscript_number")) if part)
        deadlines = [("due_date", "", "审稿截止", "P2D", "论文审稿将在两天后截止")]
        if row["status"] == "inbox":
            deadlines.append(("reply_due_date", "-reply", "邀请回复截止", "P1D", "审稿邀请需要在明天前回复"))
        for field, uid_suffix, label, lead, reminder in deadlines:
            due = row.get(field) or ""
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
                continue
            lines.extend(["BEGIN:VEVENT", f"UID:{row['id']}{uid_suffix}@reviewdesk.local", f"DTSTAMP:{stamp}",
                          f"DTSTART;VALUE=DATE:{due.replace('-', '')}",
                          f"SUMMARY:{_ics_escape(label + ' · ' + row['title'])}",
                          f"DESCRIPTION:{_ics_escape(description)}", "BEGIN:VALARM", "ACTION:DISPLAY",
                          f"TRIGGER:-{lead}", f"DESCRIPTION:{reminder}", "END:VALARM", "END:VEVENT"])
    return "\r\n".join(_ics_fold(line) for line in [*lines, "END:VCALENDAR", ""])


def bibliography(row: dict, format_: str) -> str:
    authors = row.get("authors") or ""
    authors = authors if isinstance(authors, list) else re.split(r"[;；\n]", authors)
    authors = [" ".join(author.split()) for author in authors if author.strip()]
    fields = {"title": row.get("title"), "journal": row.get("journal"), "doi": row.get("doi"),
              "author": " and ".join(authors)}
    if format_ == "ris":
        tags = {"title": "TI", "journal": "JO", "doi": "DO"}
        entries = [f"{tag}  - {' '.join(fields[key].split())}" for key, tag in tags.items() if fields[key]]
        return "\r\n".join(["TY  - JOUR", *entries, *(f"AU  - {author}" for author in authors), "ER  - ", ""])
    escapes = str.maketrans({"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&",
                            "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_"})
    entries = ",\n".join(f"  {key} = {{{' '.join(value.split()).translate(escapes)}}}"
                          for key, value in fields.items() if value)
    return f"@article{{review{row['id'][:8]},\n{entries}\n}}\n"
