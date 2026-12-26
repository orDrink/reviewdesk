"""Extract review-package metadata without contacting external services."""

import email
import email.policy
import hashlib
import io
import mimetypes
import re
import stat
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date
from functools import cached_property
from pathlib import PurePosixPath

import pymupdf as fitz
from bs4 import BeautifulSoup
from docx import Document

from .pdf_reading import MAX_PDF_PAGES, MAX_TEXT_CHARS, page_text


MAX_FILE_BYTES = 100 * 1024 * 1024
MAX_PACKAGE_BYTES = 220 * 1024 * 1024
MAX_PACKAGE_FILES = 100
PASTED_NOTIFICATION_NAME = "粘贴的审稿通知.txt"
MAX_NOTIFICATION_BYTES = 512 * 1024

MIME_TYPES = {
    ".pdf": "application/pdf",
    ".zip": "application/zip",
    ".eml": "message/rfc822",
    ".mht": "message/rfc822",
    ".mhtml": "message/rfc822",
    ".ris": "application/x-research-info-systems",
    ".bib": "application/x-bibtex",
}
TEXT_SUFFIXES = {".txt", ".md", ".tex", ".csv", ".tsv", ".ris", ".bib"}
HTML_SUFFIXES = {".htm", ".html", ".xhtml"}
DOI_PATTERN = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Z0-9]+)", re.IGNORECASE)
LABELED_FIELDS = {
    "title": r"(?:(?:full|manuscript|article|paper)\s+title|title|稿件标题|稿件题目|论文标题|论文题目|文章标题|题目)",
    "journal": r"(?:journal(?:\s+(?:name|title))?|期刊(?:名称|名)?|刊名)",
    "manuscript_number": r"(?:(?:manuscript|submission|paper|article)\s*(?:id|no\.?|number|#|reference)|(?:ms\.?\s*(?:ref\.?\s*)?|ref(?:erence)?\.?\s*[:：]?\s*(?:ms\.?\s*)?)no\.?|稿(?:件)?号|稿件编号|稿件ID|投稿编号|文章编号)",
}
FRONT_LABELS = {
    "authors": r"(?:order[ \t]+of[ \t]+authors|author[ \t]+(?:list|names?)|authors?|作者(?:顺序|名单|姓名|信息)?)",
    "abstract": r"(?:a[ \t]*b[ \t]*s[ \t]*t[ \t]*r[ \t]*a[ \t]*c[ \t]*t|"
                r"summary[ \t]+of[ \t]+(?:the[ \t]+)?(?:manuscript|paper)|摘[ \t]*要|内容摘要)",
    "keywords": r"(?:key[ \t-]*words?|index[ \t]+terms?|关[ \t]*键[ \t]*词|主题词)",
    "affiliations": r"(?:(?:author[ \t]+)?affiliations?|author[ \t]+institutions?|作者(?:所属)?(?:单位|机构)|单位|机构)",
}
FRONT_LABEL_PATTERN = "|".join(FRONT_LABELS.values())
FRONT_HEADING = re.compile(
    rf"^[ \t]*[*†‡]?[ \t]*(?:{'|'.join(LABELED_FIELDS.values())}|{FRONT_LABEL_PATTERN}|"
    r"first author|(?:corresponding|co-?corresponding) authors?|通讯作者|通信作者|article type|manuscript type|"
    r"section/category|additional information|conflict of interest|funding(?: sources?)?|"
    r"author contributions?|highlights?|graphical abstract|cover letter|doi|date|subject|from|to|"
    r"审稿截止(?:日期)?|邀请回复(?:截止)?|稿件类型|文章类型|邮件主题)[ \t]*[:：\t]|"
    r"^[ \t]*(?:powered by|editorial manager and produxion manager|copyright|all rights reserved)\b|"
    r"^[ \t]*(?:(?:\d+(?:\.\d+)*[.)、]?[ \t]+)|(?:[一二三四五六七八九十][、.．][ \t]*))?"
    r"(?:introduction|references?|supporting information|supplementary information|引[ \t]*言|前[ \t]*言|参考文献)"
    r"[ \t]*[:：]|"
    r"^[ \t]*(?:(?:\d+(?:\.\d+)*[.)、]?[ \t]+)|(?:[一二三四五六七八九十][、.．][ \t]*))?"
    r"(?:introduction|materials?(?: and methods?)?|methods?|results(?: and discussion)?|discussion|conclusions?|"
    r"references?|acknowledg(?:e)?ments?|references and notes|supporting information|supplementary information|"
    r"highlights?|graphical abstract|引[ \t]*言|绪[ \t]*论|前[ \t]*言|实[ \t]*验(?:部分|方法)?|材[ \t]*料与方法|参考文献|结论|致谢|"
    rf"{FRONT_LABEL_PATTERN})[ \t]*[.:：]?[ \t]*$",
    re.IGNORECASE,
)
AFFILIATION_TERMS = re.compile(
    r"\b(?:university|universit[eé]|universit[aà]t?|college|school|department|laboratory|laboratories|"
    r"institut(?:e|ion)|faculty|academy|centre|center|hospital|division|research foundation|national lab)\b|"
    r"大学|学院|研究院|研究所|实验室|研究中心|工程中心|研究部|附属医院",
    re.IGNORECASE,
)
AFFILIATION_NUMBER = re.compile(r"^(?:\d{1,2}[.)、.]?[ \t]*|[⁰¹²³⁴⁵⁶⁷⁸⁹]+[ \t]*|[a-z][.)][ \t]+)(?=\D)")
AUTHOR_REF = re.compile(r"(?<=\D)[ \t]*[0-9⁰¹²³⁴⁵⁶⁷⁸⁹]+(?:[ \t]*[,–-][ \t]*[0-9⁰¹²³⁴⁵⁶⁷⁸⁹]+)*")
AUTHOR_SYMBOL = re.compile(r"[*†‡§¶#∗]+")
NAME_PARTICLES = {"al", "bin", "da", "de", "del", "della", "der", "di", "dos", "du", "la", "le", "van", "von", "zu"}
PDF_LINE_NUMBER = re.compile(r"^[ \t]*(\d{1,4})(?:[ \t]+(.*)|$)")
REVIEW = r"\breview(?:[ \t]+(?:report|comments?|recommendation))?\b(?![ \t]+(?:invitation|request))"
REVIEW_DUE = re.compile(
    rf"{REVIEW}[ \t]+(?:(?:is|are|will be)[ \t]+)?(?:due(?:[ \t]+date)?|deadline|(?:submission[ \t]+)?date[ \t]+due|required[ \t]+by)|"
    rf"(?:due[ \t]+date|deadline)[ \t]+(?:for[ \t]+)?(?:(?:submitting|completing)[ \t]+)?(?:(?:the|your)[ \t]+)?{REVIEW}|"
    rf"\b(?:submit|complete|return|send|provide|receive)[ \t]+(?:[\w'-]+[ \t]+){{0,6}}{REVIEW}[ \t]+(?:by|before|on|within|no[ \t]+later[ \t]+than)\b|"
    r"(?:审稿|评审|评阅|提交审稿意见)(?:报告|意见)?[ \t]*(?:提交)?(?:截止|期限|到期)(?:日期|时间)?",
    re.IGNORECASE,
)
GENERAL_DUE = re.compile(r"^[ \t]*(?:due(?:[ \t]+date)?|deadline|截止(?:日期|时间)?)(?=[ \t]*[:：\d]|[ \t]*$)", re.IGNORECASE)
REPLY_DUE = re.compile(
    r"\b(?:invitation(?: response)?|acceptance|response|reply)[ \t]+(?:deadline|due(?:[ \t]+date)?|by)|"
    r"\b(?:accept|decline|respond|reply)\b[^.!?;\n]{0,75}?\b(?:by|before|no later than)\b|"
    r"(?:回复邀请|邀请回复|接受邀请|答复邀请)[ \t]*(?:截止|期限|到期)(?:日期|时间)?",
    re.IGNORECASE,
)
CHINESE_DUE_BEFORE_REVIEW = re.compile(r"(?:于|在)[ \t]*([^\n。；，,]{4,55}?)(?:之前|前)[，, \t]*(?:完成|提交|返回)(?:本次|您的?)?(?:审稿|评审|评阅|审阅)")
MAIL_HEADER = re.compile(r"(?<!\w)(?:sent|date|to|from|subject|收件人|发件人|日期|发送时间|主题)[ \t]*[:：]", re.IGNORECASE)
MONTH_NAME = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
MONTHS = {name: index for index, name in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
DATE_TOKENS = re.compile(
    rf"(?<!\d)20\d{{2}}\s*[-./年]\s*\d{{1,2}}\s*[-./月]\s*\d{{1,2}}(?:\s*日)?(?!\d)|"
    rf"\b{MONTH_NAME}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+20\d{{2}}\b|"
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?[\s-]+{MONTH_NAME}\.?,?[\s-]+20\d{{2}}\b|"
    r"(?<!\d)\d{1,2}[/-]\d{1,2}[/-]20\d{2}(?!\d)",
    re.IGNORECASE,
)


@dataclass
class ImportedFile:
    name: str
    body: bytes
    kind: str
    mime: str
    pages: list[tuple[int, str]] = field(default_factory=list)
    page_count: int = 0
    metadata: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    notice_bodies: list[tuple[str | bytes, bytes]] = field(default_factory=list)
    key: str = ""
    role: str = "attachment"
    revision: int | None = None

    @cached_property
    def sha256(self):
        return hashlib.sha256(self.body).hexdigest()


@dataclass(frozen=True)
class UploadInput:
    key: str
    name: str
    body: bytes


def safe_name(name):
    name = re.sub(r"[\x00-\x1f\x7f]", "", str(name or ""))
    return PurePosixPath(name.replace("\\", "/")).name[:240] or "未命名附件"


def decode_text(raw):
    encodings = ["utf-8-sig", "gb18030", "cp1252"]
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings.insert(0, "utf-16")
    for encoding in encodings:
        try:
            return raw.decode(encoding)
        except UnicodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def neat_text(value):
    return " ".join(str(value or "").split()).strip()


def pasted_notification(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("请粘贴审稿通知的正文。")
    body = text.encode("utf-8")
    if len(body) > MAX_NOTIFICATION_BYTES:
        raise ValueError("粘贴的审稿通知超过 512 KB，请以邮件或文本文件导入。")
    return PASTED_NOTIFICATION_NAME, body


def measured_date(value):
    value = unicodedata.normalize("NFKC", value)
    iso_date = re.search(r"(?<!\d)(20\d{2})\s*[-./年]\s*(\d{1,2})\s*[-./月]\s*(\d{1,2})(?:\s*日)?(?!\d)", value)
    month_first = re.search(rf"\b({MONTH_NAME})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?[,]?\s+(20\d{{2}})\b", value, re.IGNORECASE)
    day_first = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s-]+({MONTH_NAME})\.?[,]?[\s-]+(20\d{{2}})\b", value, re.IGNORECASE)
    numeric = re.search(r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](20\d{2})(?!\d)", value)
    try:
        if iso_date:
            return date(*map(int, iso_date.groups())).isoformat()
        if month_first or day_first:
            if month_first:
                month, day, year = month_first.groups()
            else:
                day, month, year = day_first.groups()
            return date(int(year), MONTHS[month[:3].lower()], int(day)).isoformat()
        if numeric:
            first, second, year = map(int, numeric.groups())
            if first > 12 or first == second:
                return date(year, second, first).isoformat()
            if second > 12:
                return date(year, first, second).isoformat()
    except ValueError:
        return ""
    return ""


def _due_candidates(sample):
    """Prefer review-specific wording and keep explicit reply deadlines out of the result."""
    explicit, generic = [], []
    lines = sample.splitlines()
    for index, line in enumerate(lines):
        reviews = list(REVIEW_DUE.finditer(line))
        replies = list(REPLY_DUE.finditer(line))
        for marker in reviews:
            boundaries = [match.start() for match in (*reviews, *replies) if match.start() >= marker.end()]
            displayed = line[marker.end():min(boundaries, default=len(line))][:130]
            explicit.append(_date_after_marker(displayed, lines, index))
        explicit.extend(match.group(1) for match in CHINESE_DUE_BEFORE_REVIEW.finditer(line))
        if not reviews and not replies:
            marker = GENERAL_DUE.search(line)
            if marker:
                generic.append(_date_after_marker(line[marker.end():], lines, index))
    candidates = explicit or generic
    dates = set()
    for candidate in candidates:
        text = unicodedata.normalize("NFKC", candidate)
        dates.update(value for match in DATE_TOKENS.finditer(text) if (value := measured_date(match.group())))
    return sorted(dates), bool(candidates)


def _date_after_marker(text, lines, index):
    if re.fullmatch(r"[\s:：]*(?:by|before|on|within)?[\s:：]*", text, re.IGNORECASE) and index + 1 < len(lines):
        following = lines[index + 1].lstrip()
        if not (REVIEW_DUE.search(following) or REPLY_DUE.search(following) or MAIL_HEADER.match(following)):
            text = following
    header = MAIL_HEADER.search(text)
    if header:
        text = text[:header.start()]
    return text[:130]


def _invitation_journal(sample):
    subject = re.search(r"^[ \t]*(?:subject|主题)[ \t]*[:：][ \t]*([^\r\n]{1,400})", sample, re.IGNORECASE | re.MULTILINE)
    if not subject:
        return ""
    title = subject.group(1)
    match = re.search(r"\b(?:invitation|request|reminder)\s+to\s+review\s+(?:a\s+manuscript\s+)?for\s+(.+)", title, re.IGNORECASE)
    if not match:
        return ""
    name = re.split(r"\s+(?:[-–—|:]\s*)?(?:manuscript|submission|paper)\s*(?:id|number|#|no\.)|\s+[|–—]\s*", match.group(1), maxsplit=1, flags=re.IGNORECASE)[0]
    return neat_text(name.strip("[]<>\"“”"))


def _field_heading(line):
    return FRONT_HEADING.search(line) or REVIEW_DUE.search(line) or REPLY_DUE.search(line)


def _person_name(name):
    tokens = name.split()
    if re.fullmatch(r"[\u3400-\u9fff·]{2,8}", name):
        return True
    return (
        2 <= len(tokens) <= 6
        and tokens[0][0].isupper()
        and tokens[-1][0].isupper()
        and all(token.casefold() in NAME_PARTICLES or (
            token[0].isupper() and all(character.isalpha() or character in ".-'’‐‑" for character in token)
        ) for token in tokens)
    )


def _parse_byline(line):
    if not line or "@" in line or "://" in line or AFFILIATION_TERMS.search(line):
        return []
    line = AUTHOR_REF.sub("", line)
    line = AUTHOR_SYMBOL.sub("", line)
    names = [neat_text(part) for part in re.split(r"[,;，；、&]|\s+(?:and|与|和)\s+", line, flags=re.I)]
    names = [name for name in names if name]
    return names if names and all(_person_name(name) for name in names) else []


def _labeled_names(line):
    if not (names := _parse_byline(line)) and not AFFILIATION_TERMS.search(line):
        # Keep the order used in forms that spell names as Surname, Given Name.
        names = [neat_text(part) for part in re.split(r"[;；]", line) if part.strip()]
        for name in names:
            last, separator, given = name.partition(",")
            if not separator or not _person_name(neat_text(given + " " + last)):
                return []
    return names


def _format_affiliations(parts):
    records = []
    numbered = bool(AFFILIATION_NUMBER.match(parts[0]))
    for line in parts:
        starts_unit = bool(AFFILIATION_NUMBER.match(line))
        wrapped = records and (records[-1].endswith((",", "，", "-", "‐")) or line[:1].islower())
        if not records or starts_unit or not numbered and not wrapped and AFFILIATION_TERMS.search(line):
            records.append(line)
        else:
            records[-1] += " " + line
    return "\n".join(neat_text(record) for record in records)


def _front_sections(sample, invitation):
    lines = sample.splitlines()
    values = {}
    expressions = {
        key: re.compile(
            rf"^[ \t]*{label}(?:[ \t]*[.:：—–]+[ \t]*|[ \t]+(?=\S)|[ \t]*$)"
            if key == "abstract" else rf"^[ \t]*{label}(?:[ \t]*[:：—–]+[ \t]*|\t+|[ \t]*$)",
            re.IGNORECASE,
        )
        for key, label in FRONT_LABELS.items()
    }
    for index, line in enumerate(lines):
        for key, expression in expressions.items():
            match = expression.match(line)
            if not match or key in values:
                continue
            parts = [line[match.end():].strip()]
            maximum_lines = {"abstract": 180, "authors": 12, "keywords": 12, "affiliations": 30}[key]
            for following in lines[index + 1:index + 1 + maximum_lines]:
                if _field_heading(following) or (
                    invitation and re.match(r"^[ \t]*(?:Dear\b|Please\b|Best regards\b|Sincerely\b|"
                                            r"To (?:view|submit)\b|尊敬的|敬请|此致|请点击)", following, re.I)
                ):
                    break
                entry = following.strip()
                if entry:
                    if key == "authors" and not _labeled_names(entry):
                        break
                    parts.append(entry)
            parts = [part for part in parts if part]
            if not parts:
                continue
            if key == "abstract":
                value = neat_text(" ".join(parts))
                if 20 <= len(value) <= 22_000:
                    values[key] = value
            elif key == "authors":
                lines_with_names = [_labeled_names(part) for part in parts]
                if all(lines_with_names):
                    values[key] = "; ".join(name for names in lines_with_names for name in names)
            elif key == "affiliations":
                values[key] = _format_affiliations(parts)
            else:
                value = neat_text(" ".join(parts))
                if len(value) <= 2_000:
                    values[key] = value.rstrip(";；")
    return values


def extract_metadata(text, *, invitation=False, warnings=None):
    sample = text[:50_000 if invitation else 32_000]
    if invitation:
        sample = re.sub(r"^[ \t]*(?:>[ \t]*)+", "", sample, flags=re.MULTILINE)
    values = {}
    separator = r"(?:[ \t]*[:：]|\t+|[ \t]*\r?\n)" if invitation else r"[ \t]*[:：]"
    for label, expression in LABELED_FIELDS.items():
        match = re.search(rf"^[ \t]*{expression}{separator}[ \t]*(?:\r?\n[ \t]*)?([^\r\n]{{1,500}})", sample, re.MULTILINE | re.IGNORECASE)
        if match:
            values[label] = neat_text(match.group(1))
    if invitation and not values.get("manuscript_number"):
        match = re.search(r"\b(?:manuscript|submission)\s*(?:(?:id|no\.?|number|#)\s*)?[:#]?\s*([A-Z][A-Z0-9]{0,20}(?:[-.][A-Z0-9]{1,24}){1,4})\b", sample, re.IGNORECASE)
        if match:
            values["manuscript_number"] = match.group(1)
    if invitation and not values.get("title"):
        title_match = re.search(r'\bentitled\s*[:：]?\s*["“]([^"”\r\n]{5,500})["”]', sample, re.IGNORECASE)
        if title_match:
            values["title"] = neat_text(title_match.group(1))
    if invitation and not values.get("journal") and (journal := _invitation_journal(sample)):
        values["journal"] = journal

    due_dates, due_detected = _due_candidates(sample) if invitation else ([], False)
    if len(due_dates) == 1:
        values["due_date"] = due_dates[0]
    elif warnings is not None:
        if due_dates:
            warnings.append(f"识别到多个审稿截止日期（{', '.join(due_dates)}），请核对后手动填写。")
        elif due_detected:
            warnings.append("检测到截止日期提示，日期格式或年份待人工确认。")

    doi = re.search(r"^[ \t]*(?:doi|digital object identifier)[ \t]*[:：][ \t]*(?:https?://(?:dx\.)?doi\.org/)?"
                    + DOI_PATTERN.pattern, sample, re.IGNORECASE | re.MULTILINE)
    if doi and not invitation:
        values["doi"] = doi.group(1).rstrip(".,;)")
    return {**values, **_front_sections(sample, invitation)}


def _html_content(raw):
    soup = BeautifulSoup(raw, "html.parser")
    metadata = {}
    aliases = {
        "citation_title": "title", "dc.title": "title", "citation_journal_title": "journal",
        "prism.publicationname": "journal", "citation_doi": "doi", "citation_author": "authors",
        "dc.creator": "authors", "citation_abstract": "abstract", "citation_keywords": "keywords",
        "citation_keyword": "keywords", "citation_author_institution": "affiliations",
        "citation_affiliation": "affiliations",
    }
    for element in soup.find_all("meta"):
        name = str(element.get("name") or element.get("property") or "").lower()
        key = aliases.get(name)
        value = neat_text(element.get("content"))
        if key in {"authors", "keywords", "affiliations"} and value:
            previous = metadata.get(key)
            separator = "\n" if key == "affiliations" else "; "
            if not previous or value not in previous.split(separator):
                metadata[key] = f"{previous}{separator}{value}" if previous else value
        elif key and value:
            metadata.setdefault(key, value)
    html_title = neat_text(soup.title.get_text(" ", strip=True)) if soup.title else ""
    for tag in soup(["script", "style", "template", "noscript"]):
        tag.decompose()
    for row in soup.find_all("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"], recursive=False)]
        if len(cells) >= 2:
            row.replace_with("\n" + ": ".join(cells) + "\n")
    for term in soup.find_all("dt"):
        definition = term.find_next_sibling()
        if definition and definition.name == "dd":
            label = term.get_text(" ", strip=True).rstrip(":：")
            term.replace_with("\n" + label + ": " + definition.get_text(" ", strip=True) + "\n")
            definition.decompose()
    for element in soup.find_all(["p", "div", "section", "h1", "h2", "h3", "li"]):
        element.insert_before("\n")
        element.append("\n")
    for tag in soup.find_all("br"):
        tag.replace_with("\n")
    body = "\n".join(line.strip() for line in soup.get_text(" ").splitlines() if line.strip())
    return body, metadata, html_title


def _docx_content(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as container:
        members = container.infolist()
        if len(members) > 2_000 or sum(member.file_size for member in members) > MAX_PACKAGE_BYTES:
            raise ValueError("Word 文档的内部压缩体积超出解析上限。")
    document = Document(io.BytesIO(raw))
    content = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            content.append(": ".join(cells))
    metadata = {}
    title = neat_text(document.core_properties.title)
    if title:
        metadata["title"] = title
    return "\n".join(content), metadata


def _pdf_content(item, *, preview=False):
    with fitz.open(stream=item.body, filetype="pdf") as document:
        if document.needs_pass:
            raise ValueError("PDF 需要密码。请导入已解锁的副本。")
        item.page_count = document.page_count
        remaining = MAX_TEXT_CHARS
        scanned = 0
        for index in range(min(item.page_count, 5 if preview else MAX_PDF_PAGES)):
            page = document[index]
            text = page_text(page)
            if not text:
                scanned += 1
            item.pages.append((index + 1, text[:remaining]))
            remaining -= min(len(text), remaining)
            if not remaining:
                item.warnings.append("PDF 文本达到提取上限，后续内容仍可查看原件。")
                break
        if item.page_count > MAX_PDF_PAGES:
            item.warnings.append(f"仅提取前 {MAX_PDF_PAGES} 页的文本，原 PDF 保留完整。")
        if scanned and not preview:
            item.warnings.append(f"提取范围内有 {scanned} 页无可选文字。翻译或审稿时可启用本地 OCR。")
        if preview and item.pages and scanned == len(item.pages):
            item.warnings.append("PDF 前置页没有可选文字，扫描稿可先进行 OCR。")
        item.metadata = pdf_front_matter(document, leading_pages=[text for _, text in item.pages[:5]])


def pdf_front_matter(document, *, leading_pages=None):
    """Read visible submission metadata from leading PDF pages without indexing the full file."""
    if document.needs_pass:
        raise ValueError("PDF 需要密码。请导入已解锁的副本。")
    if leading_pages is None:
        leading_pages = [document[index].get_text("text", sort=True) for index in range(min(document.page_count, 5))]
    metadata_pages = [_strip_pdf_line_numbers(text.replace("\x00", "")) for text in leading_pages]
    metadata = extract_metadata("\n".join(metadata_pages))
    for page_text in metadata_pages:
        authors, affiliations = _pdf_byline(page_text)
        if authors:
            metadata["authors"] = "; ".join(authors)
            if affiliations:
                metadata["affiliations"] = affiliations
            break
    if document.page_count and not metadata.get("title"):
        embedded_title = neat_text((document.metadata or {}).get("title"))
        if re.search(r"(?:^untitled$|^microsoft word|^adobe|\.(?:docx?|pdf)$)", embedded_title, re.I):
            embedded_title = ""
        title = _pdf_title(document[0]) or embedded_title
        if title:
            metadata["title"] = title
    return metadata


def _strip_pdf_line_numbers(text):
    """Drop consecutive line numbers while retaining visible affiliation markers."""
    lines = text.splitlines()
    matches = [(index, int(number), rest or "") for index, line in enumerate(lines)
               if (match := PDF_LINE_NUMBER.match(line)) for number, rest in [match.groups()]]
    runs = []
    for index, number, rest in matches:
        if not runs or number != runs[-1][-1][1] + 1 or index - runs[-1][-1][0] > 3:
            runs.append([])
        runs[-1].append((index, number, rest))
    for run in runs:
        if len(run) >= 6:
            for index, _, rest in run:
                lines[index] = rest
    return "\n".join(lines)


def _pdf_byline(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()][:60]
    abstract = re.compile(rf"^{FRONT_LABELS['abstract']}(?:\s|[:：.]|$)", re.I)
    boundary = next((index for index, line in enumerate(lines) if abstract.match(line)), None)
    if boundary is not None:
        lines = lines[:boundary]
    for index, line in enumerate(lines):
        if index == 0 or not AFFILIATION_TERMS.search(line) or _field_heading(line):
            continue
        start = index - 1
        while start > 0 and index - start < 4 and lines[start - 1].endswith((",", ";", "，", "；", "&")):
            start -= 1
        authors = _parse_byline(" ".join(lines[start:index]))
        if not authors:
            continue
        affiliations = []
        for entry in lines[index:index + 25]:
            if _field_heading(entry) or "@" in entry or "://" in entry:
                break
            affiliations.append(entry)
        return authors, _format_affiliations(affiliations)
    if boundary is not None and boundary > 1:
        for line in reversed(lines[max(1, boundary - 4):]):
            if _field_heading(line) or "@" in line:
                continue
            authors = _parse_byline(line)
            if len(authors) >= 2:
                return authors, ""
    return [], ""


def _pdf_title(page):
    candidates = []
    content = page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    for block in content["blocks"]:
        lines = []
        font_sizes = []
        for line in block.get("lines", []):
            text = neat_text("".join(span["text"] for span in line["spans"]))
            if len(text) < 7 or re.fullmatch(r"(?:research|original|review) article|abstract|introduction|manuscript|submitted manuscript", text, re.IGNORECASE):
                continue
            if line["bbox"][1] > page.cropbox.height * 0.38:
                continue
            size = max((span["size"] for span in line["spans"] if span["text"].strip()), default=0)
            if size >= 14:
                lines.append(text)
                font_sizes.append(size)
        candidate = " ".join(lines)
        if 12 <= len(candidate) <= 500:
            candidates.append((max(font_sizes), candidate))
    return max(candidates, key=lambda candidate: candidate[0])[1] if candidates else ""


def _ris_metadata(text):
    records = {}
    for match in re.finditer(r"^([A-Z0-9]{2})\s{2}-\s*(.+)$", text, re.MULTILINE):
        tag, value = match.groups()
        if tag == "ER":
            break
        records.setdefault(tag, []).append(neat_text(value))
    result = {}
    for key, aliases in {"title": ("T1", "TI"), "journal": ("JO", "JF", "T2"), "doi": ("DO",),
                         "abstract": ("AB", "N2"), "authors": ("AU", "A1"), "keywords": ("KW",)}.items():
        values = next((records[tag] for tag in aliases if tag in records), [])
        if values:
            result[key] = "; ".join(values) if key in {"authors", "keywords"} else values[0]
    return result


def _bib_metadata(text):
    result = {}
    for match in re.finditer(r"^\s*(title|journal|journaltitle|doi|abstract|author|keywords|affiliations?)\s*=\s*[\{\"](.+?)[\}\"]\s*,?\s*$", text, re.MULTILINE | re.IGNORECASE):
        key, value = match.groups()
        key = {"author": "authors", "journaltitle": "journal", "affiliation": "affiliations"}.get(key.lower(), key.lower())
        if key == "authors":
            value = " ; ".join(value.split(" and "))
        result.setdefault(key, neat_text(value.replace("{", "").replace("}", "")))
    return result


def _parse_file(name, body, *, preview=False):
    pasted = name == PASTED_NOTIFICATION_NAME
    suffix = PurePosixPath(name).suffix.lower()
    if not pasted and body.startswith(b"%PDF-"):
        suffix = ".pdf"
    mime = MIME_TYPES.get(suffix) or mimetypes.guess_type(name)[0] or "application/octet-stream"
    item = ImportedFile(name, body, "supplement", mime)
    if suffix == ".zip":
        item.kind = "archive"
        return item
    try:
        if suffix == ".pdf":
            item.kind = "pdf"
            _pdf_content(item, preview=preview)
            return item
        if suffix == ".docx":
            item.kind = "document"
            content, metadata = _docx_content(body)
        elif suffix in HTML_SUFFIXES:
            content, metadata, _ = _html_content(body)
            scholarly_page = metadata.get("title") and any(metadata.get(key) for key in ("authors", "abstract", "doi"))
            item.kind = "document" if scholarly_page else "invitation"
            if item.kind == "invitation":
                item.notice_bodies.append((body, b"HTML"))
        elif suffix in TEXT_SUFFIXES:
            item.kind = "document"
            content = decode_text(body)
            metadata = {}
            if suffix == ".ris":
                metadata = _ris_metadata(content)
            elif suffix == ".bib":
                metadata = _bib_metadata(content)
        elif suffix in {".eml", ".mht", ".mhtml"}:
            item.kind = "invitation"
            return item
        else:
            if suffix in {".doc", ".msg", ".rar", ".7z"}:
                item.warnings.append("已保存原件。这个格式需要转换为 DOCX、EML 或 ZIP 才能自动解析。")
            return item
        content = content[:MAX_TEXT_CHARS].replace("\x00", "")
        item.pages = [(1, content)]
        item.page_count = 1
        warnings = []
        extracted = extract_metadata(content, invitation=suffix not in HTML_SUFFIXES or item.kind == "invitation",
                                     warnings=warnings)
        if pasted or ((extracted.get("due_date") or warnings) and suffix not in {".bib", ".ris"}):
            item.kind = "invitation"
            item.warnings.extend(warnings)
        if pasted and not extracted.get("due_date") and not warnings:
            item.warnings.append("通知中未识别到审稿截止日期，请根据期刊要求核对。")
        item.metadata = {**metadata, **extracted}
    except Exception as error:
        if item.kind == "pdf" and not item.pages:
            item.page_count = 0
        item.warnings.append(f"无法解析文本，原件已保存。{error}")
    return item


def _mail_parts(raw, item):
    message = email.message_from_bytes(raw, policy=email.policy.default)
    body = message.get_body(preferencelist=("plain", "html"))
    content = ""
    html_metadata = {}
    if body is not None:
        value = body.get_content()
        if isinstance(value, bytes):
            value = decode_text(value)
        if body.get_content_type() == "text/html":
            content, html_metadata, _ = _html_content(value)
            item.notice_bodies.append((value, b"HTML"))
        else:
            content = str(value)
            html_part = message.get_body(preferencelist=("html",))
            if html_part is not None:
                try:
                    html = html_part.get_content()
                    if isinstance(html, (str, bytes)):
                        item.notice_bodies.append((html, b"HTML"))
                except (LookupError, TypeError, ValueError):
                    item.warnings.append("无法读取邮件的 HTML 版本，已保留纯文本。")
            item.notice_bodies.append((content, b"PLAIN"))
    subject = neat_text(message.get("Subject"))
    text = f"Subject: {subject}\n{content}"[:MAX_TEXT_CHARS]
    item.pages = [(1, text.replace("\x00", ""))]
    item.page_count = 1
    item.metadata = {**html_metadata, **extract_metadata(text, invitation=True, warnings=item.warnings)}
    for index, attachment in enumerate(message.iter_attachments(), start=1):
        name = attachment.get_filename()
        if attachment.get_content_type() == "message/rfc822":
            nested = attachment.get_payload()
            if nested:
                yield name or f"转发邮件-{index}.eml", nested[0].as_bytes(policy=email.policy.default)
            continue
        payload = attachment.get_payload(decode=True)
        if payload is not None:
            suffix = mimetypes.guess_extension(attachment.get_content_type()) or ".bin"
            yield name or f"邮件附件-{index}{suffix}", payload


def collect_uploads(uploads, *, preview=False):
    """Keep each original and safely enumerate supported archive children in memory."""
    files = []
    weight = 0

    def add(name, body, key, depth=0):
        nonlocal weight
        if len(body) > MAX_FILE_BYTES:
            raise ValueError(f"{safe_name(name)} 超过单文件 100 MB 上限。")
        if len(files) >= MAX_PACKAGE_FILES or weight + len(body) > MAX_PACKAGE_BYTES:
            raise ValueError("单次导入最多处理 100 个文件、原件与解包内容合计 220 MB。")
        weight += len(body)
        item = _parse_file(safe_name(name), body, preview=preview)
        item.key = key
        files.append(item)
        if item.kind not in {"archive", "invitation"}:
            return
        if depth >= 3 and (item.kind == "archive" or item.mime == "message/rfc822"):
            item.warnings.append("达到三层附件解包限制，已保存原件。")
            return
        try:
            if item.kind == "archive":
                with zipfile.ZipFile(io.BytesIO(body)) as archive:
                    for index, member in enumerate(archive.infolist()):
                        path = PurePosixPath(member.filename.replace("\\", "/"))
                        mode = member.external_attr >> 16
                        if member.is_dir() or "__MACOSX" in path.parts or path.name in {".DS_Store", "Thumbs.db"}:
                            continue
                        if path.is_absolute() or ".." in path.parts or re.match(r"^[A-Za-z]:", str(path)) or stat.S_ISLNK(mode):
                            item.warnings.append(f"跳过不安全的 ZIP 条目：{safe_name(member.filename)}")
                            continue
                        if member.flag_bits & 1:
                            item.warnings.append(f"跳过加密 ZIP 条目：{path.name}")
                            continue
                        if member.file_size > MAX_FILE_BYTES or weight + member.file_size > MAX_PACKAGE_BYTES or len(files) >= MAX_PACKAGE_FILES:
                            item.warnings.append(f"跳过超出解包上限的 ZIP 条目：{path.name}")
                            continue
                        try:
                            with archive.open(member) as stream:
                                data = stream.read(min(MAX_FILE_BYTES, MAX_PACKAGE_BYTES - weight) + 1)
                            add(path.name, data, f"{key}/{index}", depth + 1)
                        except (ValueError, RuntimeError, zipfile.BadZipFile, OSError, NotImplementedError):
                            item.warnings.append(f"无法解包 ZIP 条目：{safe_name(member.filename)}")
            elif item.mime == "message/rfc822":
                for index, (attachment_name, payload) in enumerate(_mail_parts(body, item)):
                    if len(payload) > MAX_FILE_BYTES or weight + len(payload) > MAX_PACKAGE_BYTES or len(files) >= MAX_PACKAGE_FILES:
                        item.warnings.append(f"跳过超出附件上限的邮件附件：{safe_name(attachment_name)}")
                        continue
                    add(attachment_name, payload, f"{key}/{index}", depth + 1)
        except (ValueError, RuntimeError, zipfile.BadZipFile, OSError, TypeError, LookupError) as error:
            item.warnings.append(f"附件解包中断，原件已保存。{error}")

    for index, upload in enumerate(uploads):
        if isinstance(upload, UploadInput):
            add(upload.name, upload.body, upload.key)
        else:
            name, body = upload
            add(name, body, f"upload:{index}")
    return files
