"""Read PDF text in page order while retaining physical page references."""

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pymupdf


MAX_TEXT_CHARS = 1_500_000
MAX_PDF_PAGES = 600


@dataclass(frozen=True)
class Line:
    left: float
    top: float
    right: float
    bottom: float
    text: str


def _horizontal_lines(page):
    contents = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)
    lines = []
    for block in contents["blocks"]:
        for line in block.get("lines", ()):
            if line.get("wmode") or line.get("dir", (1, 0))[0] < 0.99:
                return []
            spans = line["spans"]
            text = "".join(span["text"] for span in spans).replace("\x00", "").strip()
            if text:
                lines.append(Line(*line["bbox"], text))
    return lines


def _column_divider(lines, width):
    # Require sustained parallel text on both sides of a gutter. Titles, page
    # numbers, and short table cells alone are weak evidence of two columns.
    substantial = [line for line in lines if len(line.text) >= 15 and line.right - line.left >= width * .13]
    gutter = width * .012
    best = None
    for fraction in (.50, .48, .52, .46, .54):
        divider = width * fraction
        left = [line for line in substantial if line.right <= divider - gutter / 2]
        right = [line for line in substantial if line.left >= divider + gutter / 2]
        if len(left) < 3 or len(right) < 3:
            continue
        top = max(min(line.top for line in left), min(line.top for line in right))
        bottom = min(max(line.bottom for line in left), max(line.bottom for line in right))
        if bottom - top < 24:
            continue
        crossings = len(substantial) - len(left) - len(right)
        score = min(len(left), len(right)) * 2 - crossings
        if score >= 3 and (best is None or score > best[0]):
            best = (score, divider)
    return best[1] if best else None


def _ordered_lines(lines, divider):
    left, right = [], []
    for line in sorted(lines, key=lambda item: (round(item.top / 3), item.left)):
        if line.right <= divider:
            left.append(line)
        elif line.left >= divider:
            right.append(line)
        else:
            yield from left
            yield from right
            left, right = [], []
            yield line
    yield from left
    yield from right


def page_text(page):
    """Extract native text and put clear two-column pages in column order."""
    lines = _horizontal_lines(page)
    divider = _column_divider(lines, page.cropbox.width)
    if divider is None:
        return page.get_text("text", sort=True).replace("\x00", "").strip()
    parts = []
    previous = None
    for line in _ordered_lines(lines, divider):
        if previous is not None and (line.top < previous.top - 4 or line.top - previous.bottom > 9):
            parts.append("")
        parts.append(line.text)
        previous = line
    return "\n".join(parts)


@contextmanager
def _open_pdf(path):
    try:
        with pymupdf.open(path, filetype="pdf") as document:
            if document.needs_pass:
                raise ValueError("PDF 需要密码。请导入已解锁的副本。")
            yield document
    except (pymupdf.FileDataError, pymupdf.EmptyFileError) as error:
        raise ValueError("无法读取 PDF 原件，请检查文件或重新导入。") from error


def read_page(path: Path, page: int):
    with _open_pdf(path) as document:
        if not 1 <= page <= document.page_count:
            raise KeyError("找不到该页")
        return {"page": page, "text": page_text(document[page - 1])[:MAX_TEXT_CHARS]}


def read_pdf(path: Path, check_cancelled):
    """Re-read an original PDF for the model and account for every physical page."""
    pages, truncated = [], []
    remaining = MAX_TEXT_CHARS
    with _open_pdf(path) as document:
        total = document.page_count
        for index in range(min(total, MAX_PDF_PAGES)):
            check_cancelled()
            text = page_text(document[index])
            if len(text) > remaining:
                truncated.append(index + 1)
            pages.append({"page": index + 1, "text": text[:remaining]})
            remaining -= min(remaining, len(text))
            if not remaining:
                break
    return pages, {"total_pages": total, "truncated_pages": truncated,
                   "unindexed_pages": total - len(pages), "extracted_chars": sum(len(page["text"]) for page in pages)}
