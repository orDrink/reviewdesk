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
    r"\bconfidential\b|\b(?:to|for)\s+(?:the\s+)?editors?\b|编辑.*(?:保密|意见|专阅)|保密.*编辑|仅供编辑",
    re.I,
)
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
EDITOR_TARGET = r"(?:to|for)\s+(?:the\s+)?(?:handling\s+|associate\s+)?editors?(?:[- ]in[- ]chief)?"
REVIEWER_PREFIX = r"(?:reviewer(?:['’]s)?\s+)?"
LABEL_END = r"\s*(?:[:：·—–]|\s-\s|$)"
EDITOR_LABEL = re.compile(
    rf"^{REVIEWER_PREFIX}(?:(?:confidential|private|editor[ -]only)(?:\s+(?:comments?|notes?|remarks?))?"
    rf"(?:\s+{EDITOR_TARGET})?|(?:(?:comments?|notes?|remarks?)\s+)?{EDITOR_TARGET}"
    rf"|(?:(?:decision|final|overall|editorial)\s+)?recommendation(?:\s+{EDITOR_TARGET}|\s+for publication)?"
    r"|(?:(?:editorial|final)\s+)?decision"
    r"|(?:给|致|供)编辑(?:部)?(?:的)?(?:保密|私密)?(?:意见|建议|留言)?|编辑(?:部)?(?:保密|专阅)?意见"
    r"|仅供编辑(?:部)?(?:参考|阅读|审阅|查看)?|编辑专阅|保密意见|审稿结论|推荐决策|处理建议)"
    rf"(?:\s*(?:only|[（(](?:confidential|private|editor[ -]only|optional|required|保密|仅编辑可见|选填)[）)]))?{LABEL_END}",
    re.I,
)
AUTHOR_LABEL = re.compile(
    rf"^{REVIEWER_PREFIX}(?:(?:comments?|notes?|remarks?)\s+(?:to|for)\s+(?:the\s+)?authors?"
    rf"|author\s+comments?|给作者的意见|致作者(?:的意见)?|作者意见){LABEL_END}", re.I,
)
SETEXT_RULE = re.compile(r"^\s{0,3}(?:=+|-{2,})\s*$")
LIST_PREFIX = re.compile(r"^(?:>\s*|[-*+]\s+)+")


def _review_lines(markdown: str):
    """Use one section boundary for author files and both handoff panes."""
    source = markdown.splitlines()
    skip_level = 0
    for index, line in enumerate(source):
        stripped = LIST_PREFIX.sub("", line.strip())
        heading = HEADING.match(stripped)
        content = heading[2] if heading else stripped
        label = re.sub(r"[*_\x60]+", "", LIST_PREFIX.sub("", content)).strip()
        underlined = not heading and index + 1 < len(source) and SETEXT_RULE.fullmatch(source[index + 1])
        level = len(heading[1]) if heading else 1 if underlined and "=" in source[index + 1] else 2
        if ((heading or underlined) and EDITOR_HEADING.search(content)) or EDITOR_LABEL.match(label):
            skip_level = min(skip_level or level, level)
        elif heading:
            # A quoted heading or a nested subheading inside a private block
            # is part of the block unless it explicitly resumes the author section.
            if level <= skip_level and (HEADING.match(line) or AUTHOR_LABEL.match(label)):
                skip_level = 0
        elif AUTHOR_LABEL.match(label):
            skip_level = 0
        yield index + 1, line, bool(skip_level)


def author_markdown(markdown: str) -> str:
    """Omit explicitly labeled editor sections in drafts and pasted reviews."""
    return "\n".join(line for _, line, private in _review_lines(markdown) if not private).strip() + "\n"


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
        # Remove a quote marker before unescaping, preserving escaped comparisons such as \> 10.
        line = re.sub(r"^\s{0,3}>\s+(?![\s\d])", "", line)
        line = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda match: match[1] or match[2], line)
        line = re.sub(r"\\([\\`*_{}\[\]<>#|])", r"\1", line)
        yield 0, line.strip()


# These are reminders, never reasons to change the review or refuse to export it.
AUTHOR_CHECKS = (
    ("请核对作者版中可能包含的处理建议或保密文字", re.compile(
        r"\b(?:confidential (?:comments?|notes?)|(?:recommend|suggest)(?:ing)? "
        r"(?:a |an |the )?(?:rejection|rejecting|acceptance|accepting|(?:major|minor) revisions?))\b"
        r"|(?:建议|推荐)(?:编辑|直接|予以|予以直接)?(?:拒稿|退稿|接收|录用|大修|小修)|保密意见|仅供编辑", re.I)),
    ("作者版含待核实的原文位置或提取范围说明", re.compile(
        r"原文待核验|待人工审阅|只提取了部分内容|对照材料覆盖有限|source location to verify"
        r"|require manual review|only part of the text was extracted|comparison coverage was limited", re.I)),
    ("作者版可能留有占位文字", re.compile(
        r"\b(?:TODO|FIXME|TBD)\b|待填写|请在此填写|待补充内容|[\[【](?:待补充|待核实|insert\b)", re.I)),
    ("请检查附件名称是否含身份信息", re.compile(
        r"^(?:对照文件|Compared files)\s*·|^\s*(?:\d+[.)]\s+)?[^:\n]{1,260}\.(?:pdf|docx?|txt|html?)[：:]", re.I)),
)
TEMPLATE_METADATA = re.compile(r"^\*\*(?:稿件标题|期刊|稿件编号|Manuscript(?: ID)?|Journal)(?: · [^*]+)?\*\* · ")
TEMPLATE_SECTION = re.compile(
    r"^(?:总体评价|主要问题|次要问题|Summary|Major Comments|Minor Comments)(?: · [^*]+)?$", re.I)


def review_handoff(markdown: str) -> dict:
    """Check the supplied snapshot only, including unsaved edits. Never read candidate or model data."""
    author, editor = [], []
    checks = {}
    empty_section = None
    has_body = False

    def flag(label, number):
        item = checks.setdefault(label, {"label": label, "line": number, "count": 0})
        item["count"] += 1

    for number, line, private in _review_lines(markdown):
        if private:
            editor.append(line)
            continue
        author.append(line)
        if not line.strip():
            continue
        heading = HEADING.match(line)
        if heading and empty_section:
            flag("作者版有空标题，请补写或删除", empty_section)
        empty_section = number if heading and TEMPLATE_SECTION.fullmatch(heading[2]) else None
        if not heading and not TEMPLATE_METADATA.match(line):
            has_body = True
        for label, pattern in AUTHOR_CHECKS:
            if pattern.search(line):
                flag(label, number)
    if empty_section:
        flag("作者版有空标题，请补写或删除", empty_section)
    if not has_body:
        flag("未识别出给作者的正文，请核对分段或补写意见", 0)

    def plain(text):
        return "\n".join(line for _, line in markdown_lines(text)).strip()

    public = "\n".join(author).strip() + "\n"
    return {"author": plain(public), "author_markdown": public,
            "editor": plain("\n".join(editor)), "checks": list(checks.values())}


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
