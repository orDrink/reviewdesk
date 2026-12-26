"""Locate evidence from an external report on the selected PDF, entirely locally."""

import re

import pymupdf

from .pdf_reading import MAX_PDF_PAGES, MAX_TEXT_CHARS
from .storage import _normalize_box


# Preserve case, numbers and signs. For instance mA and MA are not interchangeable.
_HAN = r"[\u3400-\u9fff]"
_FOLD = re.compile(
    rf"(?<=[A-Za-z])-[ \t]*\r?\n[ \t]*(?=[A-Za-z])|\u00ad"
    rf"|(?<={_HAN})\s+(?={_HAN})|(?P<space>\s+)"
)
_FLAGS = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_LIGATURES


def _fold(text, positions=None):
    """Fold line breaks identically in quotes and PDF text, optionally tracking glyph offsets."""
    parts = []
    start = 0
    for match in _FOLD.finditer(text):
        parts.append(text[start:match.start()])
        if positions is not None:
            positions.extend(range(start, match.start()))
        if match.lastgroup == "space":
            parts.append(" ")
            if positions is not None:
                positions.append(match.start())
        start = match.end()
    parts.append(text[start:])
    if positions is not None:
        positions.extend(range(start, len(text)))
    return "".join(parts)


def _useful(phrase):
    letters = sum(c.isalpha() for c in phrase)
    return len(phrase) <= 2000 and (len(phrase) >= 8 and letters >= 5 or len(re.findall(_HAN, phrase)) >= 5)


def _boundary(text, offset):
    """Do not match part of a longer word, number, signed value or decimal."""
    if offset == 0 or offset == len(text):
        return True
    left, right = text[offset-1:offset+1]
    if re.match(_HAN, left) or re.match(_HAN, right):
        return True
    if right.isdigit() and left in "+−-":
        return False
    if right.isdigit() and left in ".," and offset >= 2 and text[offset-2].isdigit():
        return False
    if left.isdigit() and right in ".," and offset+1 < len(text) and text[offset+1].isdigit():
        return False
    return not (left.isalnum() and right.isalnum())


def _find(text, phrase):
    """Return the first offset, -1 for missing or -2 for more than one occurrence."""
    hit = -1
    index = text.find(phrase)
    while index >= 0:
        if _boundary(text, index) and _boundary(text, index + len(phrase)):
            if hit >= 0:
                return -2
            hit = index
        index = text.find(phrase, index + 1)
    return hit


def _glyphs(textpage):
    """Use the physical glyphs on a matching page, never geometry from a pasted report."""
    chars, boxes = [], []
    for block in textpage.extractRAWDICT()["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                for glyph in span["chars"]:
                    chars.append(glyph["c"])
                    boxes.extend([glyph["bbox"]] * len(glyph["c"]))
            chars.append("\n")
            boxes.append(None)
    offsets = []
    return _fold("".join(chars), offsets), offsets, boxes


def _rects(page, glyphs, phrase):
    text, offsets, boxes = glyphs
    hit = _find(text, phrase)
    if hit < 0:
        return []
    rects = []
    line = None
    for box in boxes[offsets[hit]:offsets[hit + len(phrase) - 1] + 1]:
        if box is None:
            if line is not None:
                rects.append(_normalize_box(page, line))
                line = None
        else:
            line = pymupdf.Rect(box) if line is None else line | pymupdf.Rect(box)
    if line is not None:
        rects.append(_normalize_box(page, line))
    if len(rects) > 60 or any(x0 >= x1 or y0 >= y1 for x0, y0, x1, y1 in rects):
        return []
    return rects


def _scan(document, page_numbers, phrases, *, across):
    """Read each page at most once per pass, sharing text and geometry across quotes."""
    hits = {}
    remaining = MAX_TEXT_CHARS
    for number in page_numbers:
        page = document[number - 1]
        try:
            tp = page.get_textpage(flags=_FLAGS)
            raw = tp.extractText()
            remaining -= len(raw)
            if across and remaining < 0:
                return None
            text = _fold(raw)
            glyphs = None
            for phrase in phrases if across else phrases[number]:
                at = _find(text, phrase)
                if at == -1:
                    continue
                key = phrase if across else (number, phrase)
                if key in hits or at == -2:
                    hits[key] = None
                else:
                    if glyphs is None:
                        glyphs = _glyphs(tp)
                    hits[key] = (number, _rects(page, glyphs, phrase))
        except (RuntimeError, ValueError):
            # A broken page prevents proof of uniqueness across the whole PDF.
            if across:
                return None
    return hits


def _mark(row, hit, status):
    if hit is None:
        row.update(location_status="ambiguous", manual_check="原句出现多次，请补充更长的唯一引文。")
    else:
        page, rects = hit
        row.update(page=page, rects=rects, verified=True, pdf_located=bool(rects), location_status=status,
                   manual_check="" if rects else "已匹配文字但无法确定高亮范围，请人工核对。")


def locate(library, file_id, issues):
    """Return fresh candidate records. The caller runs this on the PDF executor."""
    rows = []
    for issue in issues:
        page = issue.get("page")
        rows.append({**issue, "reported_page": page if type(page) is int else None,
                     "page": None, "rects": [], "verified": False, "pdf_located": False,
                     "location_status": "no_pdf", "manual_check": "未指定 PDF，请人工核对原文。"})
    if not file_id or not rows:
        return rows
    with library._pdf(file_id) as document:
        pending, targets = [], {}
        for row in rows:
            page = row["reported_page"]
            if page is not None and 1 <= page <= document.page_count:
                row["page"] = page
            phrase = _fold(row.get("quote") or "").strip()
            row.update(location_status="unmatched", manual_check="未找到可确认的原句，请核对引文和页码。")
            if not phrase and row["page"]:
                row.update(location_status="page_only", manual_check="仅有报告页码，未提供原句。")
            elif _useful(phrase):
                pending.append((row, phrase))
                if row["page"]:
                    targets.setdefault(page, set()).add(phrase)
            elif page is not None and not row["page"]:
                row["manual_check"] = "报告页码超出 PDF 范围，请核对页码和原句。"
            elif phrase:
                row["manual_check"] = "原句过短或过长，请提供一段可唯一定位的原文。"
            else:
                row["manual_check"] = "未提供页码或原句，请人工核对。"

        local = _scan(document, sorted(targets), targets, across=False)
        remaining = []
        for row, phrase in pending:
            key = (row["page"], phrase)
            if key in local:
                _mark(row, local[key], "exact")
            else:
                remaining.append((row, phrase))
        if remaining:
            matches = None
            if document.page_count <= MAX_PDF_PAGES:
                matches = _scan(document, range(1, document.page_count + 1),
                                {phrase for _, phrase in remaining}, across=True)
            for row, phrase in remaining:
                if matches is None:
                    row["manual_check"] = "无法完整检索该 PDF，未自动改页，请核对原文。"
                elif phrase in matches:
                    _mark(row, matches[phrase], "relocated")
    return rows
