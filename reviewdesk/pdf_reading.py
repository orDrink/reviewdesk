"""Read PDF text in page order while retaining physical page references."""

from contextlib import contextmanager
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import re

import pymupdf


MAX_TEXT_CHARS = 1_500_000
MAX_PDF_PAGES = 600

# Legacy Word Equation Editor encodes Adobe Symbol bytes in the private use area.
# Do not reinterpret arbitrary private glyphs from other fonts or guess matrix layout.
_SYMBOL = {0xf000 + ord(key): value for key, value in {
    **dict(zip("abgdezhqiklmnxoprstufcyw", "αβγδεζηθικλμνξοπρστυφχψω")),
    **{k: k for k in "=+<>()[]/0123456789"}, "-": "−",
    "\xa3": "≤", "\xb3": "≥", "\xb4": "×", "\xb6": "∂", "\xb7": "·",
    "\xce": "∈", "\xe5": "∑", "\xf2": "∫", "\xb1": "±", "\xa5": "∞",
}.items()}


def _section(lines):
    """Only trust short standalone submission-system labels in the top margin."""
    for line in lines:
        if line.left > 44 or line.top > 24 or len(line.text) > 140:
            continue
        label = line.text.casefold().strip()
        if re.fullmatch(r"(?:revised )?manuscript \((?:unmarked|clean)(?:, [^)]*)?\)", label):
            return "clean"
        if re.fullmatch(r"(?:revised )?manuscript \((?:marked up|marked|tracked changes)\)", label):
            return "marked"
        if label in {"manuscript", "revised manuscript", "manuscript without author details"}:
            return "main"
        if re.fullmatch(r"(?:response|reply) to (?:the )?reviewers?(?:' comments)?", label):
            return "response"
        if re.fullmatch(r"(?:revised )?(?:supplementary materials?|supporting information)(?: \([^)]+\))?", label):
            return "supplement"
        if label.startswith(("click here to access/download;figure;", "click here to access/download;graphical abstract;")):
            return "figure"
        if label.startswith(("highlights", "graphical abstract", "declaration of interest", "declaration of competing")):
            return "front"
    return ""


def _margin_numbers(lines, width):
    """A gutter can contain both the publisher's and the author's line numbering."""
    groups = defaultdict(list)
    for line in lines:
        if line.right <= width * .105 and re.fullmatch(r"[1-9]\d{0,3}", line.text):
            for side, x in (("left", line.left), ("right", line.right)):
                groups[side, round(x)].append(line)
    excluded = set()
    for group in groups.values():
        if len(group) < 6:
            continue
        group.sort(key=lambda l: l.top)
        # Reject short axis tick sequences, table indices and discontinuous runs.
        if group[-1].top - group[0].top < 85:
            continue
        if all(int(b.text) == int(a.text) + 1 and b.top - a.top > 4
               for a, b in zip(group, group[1:])):
            excluded.update(group)
    return excluded


@dataclass(frozen=True)
class Line:
    left: float
    top: float
    right: float
    bottom: float
    text: str


def _span_text(spans, slashes, used):
    # Word often draws fraction slashes on top of a space in a separate text run.
    # Only reinsert a slash at its physical position, never infer a denominator.
    size = max(s["size"] for s in spans)
    baseline = next(s["origin"][1] for s in spans if s["size"] == size)
    parts = []
    for span in spans:
        text = span["text"].replace("\x00", "")
        if not text.strip():
            for x, y in slashes:
                if span["bbox"][0] - 1 <= x <= span["bbox"][2] + 1 and abs(y - baseline) < 2:
                    text = "/"
                    used.add((x, y))
                    break
        delta = span["origin"][1] - baseline
        if (span["size"] < size * .89 and abs(delta) > size * .13 and text.strip()
                and len(text.strip()) <= 18 and parts):
            marker = "^{" if delta < 0 else "_{"
            if parts[-1].startswith(marker) and parts[-1].endswith("}"):
                marker = parts.pop()[:-1]
            text = marker + text.strip() + "}" + (" " if text.endswith(" ") else "")
        parts.append(text)
    return "".join(parts).strip()


def _horizontal_lines(page, scientific=False, diagnostics=None):
    contents = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)
    detached = {tuple(s["origin"]): Line(*line["bbox"], "⁄") for b in contents["blocks"]
                for line in b.get("lines", ()) if len(line["spans"]) == 1
                for s in line["spans"] if s["text"].strip() == "⁄"} if scientific else {}
    used = set()
    lines = []
    for block in contents["blocks"]:
        for line in block.get("lines", ()):
            if not scientific and (line.get("wmode") or line.get("dir", (1, 0))[0] < .99):
                return []
            spans = line["spans"]
            if scientific:
                for span in spans:
                    # LaTeX latexdiff draws a blue underline using repeated LASY glyphs.
                    if span["font"].startswith("LASY") and re.fullmatch(r"\s*:+\s*", span["text"]):
                        span["text"] = " "
                    elif span["font"].split("+")[-1] == "Symbol" and re.search(r"[\uf000-\uf0ff]", span["text"]):
                        span["text"] = span["text"].translate(_SYMBOL)
                        if diagnostics is not None:
                            diagnostics["legacy_math"] = True
            text = "".join(span["text"] for span in spans).replace("\x00", "").strip()
            if scientific and text:
                if text == "⁄" and len(spans) == 1:
                    continue
                if re.search(r"[=∂∑∆±×≤≥∫]", text) or (detached and len(detached) <= 256 and len(spans) > 1):
                    text = _span_text(spans, detached if len(detached) <= 256 else (), used)
            if text:
                lines.append(Line(*line["bbox"], text))
    lines.extend(value for point, value in detached.items() if point not in used)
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


def _rows(lines):
    """Join same-baseline cells after separating columns, including equation tags."""
    row = []
    for line in lines:
        if row and (abs(line.top - row[0].top) > 2.2 or line.left < row[-1].right - 1):
            yield _join_row(row)
            row = []
        row.append(line)
    if row:
        yield _join_row(row)


def _join_row(row):
    return Line(row[0].left, row[0].top, row[-1].right, max(i.bottom for i in row),
                "  ".join(i.text for i in row))


def _spanning_tables(lines, divider, width):
    """Keep numeric rows of a wide table intact on otherwise two-column pages."""
    rows = []
    for line in sorted(lines, key=lambda item: (item.top, item.left)):
        if not rows or line.top - rows[-1][0].top > 2:
            rows.append([])
        rows[-1].append(line)
    groups = []
    for row in rows:
        row.sort(key=lambda item: item.left)
        wide = (len(row) >= 4 and row[-1].right - row[0].left > width * .58
                and sum(cell.left < divider for cell in row) >= 2
                and sum(cell.right > divider for cell in row) >= 2
                and all(a.right < b.left + 1 for a, b in zip(row, row[1:])))
        if not wide:
            groups.append([row])
            continue
        prior = groups[-1][-1] if groups else []
        if (prior and len(prior) == len(row) and row[0].top - prior[0].top < 30
                and sum(min(abs(a.left-b.left), abs(a.right-b.right)) < 4
                        for a,b in zip(row, prior)) >= len(row) // 2):
            groups[-1].append(row)
        else:
            groups.append([row])
    for group in groups:
        numeric = sum(sum(bool(re.search(r"\d", cell.text)) for cell in row) >= 2 for row in group)
        for row in group:
            if len(group) >= 3 and numeric >= 2 and len(row) >= 4:
                yield _join_row(row)
            else:
                yield from row


def reading_words(page):
    """Reapply the same gutter exclusion to PDF word boxes used by the highlighter."""
    lines = _horizontal_lines(page, scientific=True)
    margin = _margin_numbers(lines, page.cropbox.width)
    by_text = defaultdict(list)
    for line in margin:
        by_text[line.text].append(line)
    words = []
    for word in page.get_text("words", sort=True):
        # The bounding box of a span can include trailing whitespace, unlike a word.
        if not any(line.left - 1 <= word[0] and word[2] <= line.right + 1 and abs(word[1] - line.top) < 2
                   for line in by_text.get(word[4], ())):
            words.append(word)
    return words


def page_text(page, *, scientific=False, diagnostics=None):
    """Extract native text and put clear two-column pages in column order."""
    lines = _horizontal_lines(page, scientific, diagnostics)
    if scientific:
        excluded = _margin_numbers(lines, page.cropbox.width)
        if diagnostics is not None:
            diagnostics.update(section=_section(lines), removed=len(excluded))
        lines = [line for line in lines if line not in excluded]
    divider = _column_divider(lines, page.cropbox.width)
    if divider is None and not scientific:
        return page.get_text("text", sort=True).replace("\x00", "").strip()
    if divider and scientific:
        lines = _spanning_tables(lines, divider, page.cropbox.width)
    parts = []
    previous = None
    ordered = _ordered_lines(lines, divider or page.cropbox.width + 1)
    for line in (_rows(ordered) if scientific else ordered):
        if previous is not None and (line.top < previous.top - 4 or line.top - previous.bottom > 9):
            parts.append("")
        parts.append(re.sub(r"[ \t]{4,}", "  ", line.text) if scientific else line.text)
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
        return {"page": page, "text": page_text(document[page - 1], scientific=True)[:MAX_TEXT_CHARS]}


def _image_regions(page, text):
    """Detect scanned pages and isolated raster equations. Ignore ordinary figures."""
    images = [pymupdf.Rect(i["bbox"]) * page.rotation_matrix for i in page.get_image_info()]
    if not text or (len(text) < 100 and any(r.get_area() > .55 * page.rect.get_area() for r in images)):
        return [("scan", (), "")] if images or not text else []
    if not images:
        return []
    tags = [(pymupdf.Rect(w[:4]) * page.rotation_matrix, w[4]) for w in page.get_text("words")
            if re.fullmatch(r"[(（]\d{1,3}(?:\.\d+)?[a-z]?[)）]", w[4])]
    regions = []
    for rect in images:
        rect = rect & page.rect
        if rect.width < 34 or not 7 <= rect.height <= page.rect.height * .19:
            continue
        tag = next((label for position, label in tags if 0 <= position.x0 - rect.x1 < page.rect.width / 2
                    and rect.y0 - 2 <= (position.y0 + position.y1) / 2 <= rect.y1 + 2), "")
        if tag or (rect.width > rect.height * 3 and rect.height < 65 and re.search(
                r"\b(?:Eqs?\.|equations?\b|formula\b)|公式|方程", text, re.I)):
            regions.append(("formula", tuple(rect), tag))
    return regions


def figure_tiles(path, number):
    """Render the dominant embedded figure as overlapping tiles for small plot labels."""
    with _open_pdf(path) as doc:
        page = doc[number - 1]
        boxes = [pymupdf.Rect(i["bbox"]) & page.rect for i in page.get_image_info()]
        b = max(boxes, key=lambda r: r.get_area(), default=pymupdf.Rect())
        if not .05 <= b.get_area() / max(1, page.rect.get_area()) <= .88:
            return []
        scale = min(3.9, 1950 / max(b.width, b.height))
        out = []
        for x in (0, .44):
            for y in (0, .44):
                rect = pymupdf.Rect(b.x0 + x*b.width, b.y0 + y*b.height,
                                    b.x0 + (x+.56)*b.width, b.y0 + (y+.56)*b.height)
                out.append(page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=rect, alpha=False).tobytes("png"))
        return out


def render_region(path, number, clip):
    with _open_pdf(path) as document:
        page = document[number - 1]
        rect = pymupdf.Rect(clip) if clip else page.rect
        scale = min(3.0 if clip else 2.2, 1900 / max(1, rect.width, rect.height))
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=rect, alpha=False).tobytes("png")


def read_pdf(path: Path, check_cancelled, *, regions=None):
    """Re-read an original PDF for the model and account for every physical page."""
    pages, truncated = [], []
    remaining = MAX_TEXT_CHARS
    math_pages, image_equations, sparse, legacy_math = [], [], [], []
    sections, figure_pages, placeholders = [], [], []
    removed = 0
    with _open_pdf(path) as document:
        total = document.page_count
        for index in range(min(total, MAX_PDF_PAGES)):
            check_cancelled()
            page = document[index]
            info = {}
            text = page_text(page, scientific=True, diagnostics=info)
            removed += info["removed"]
            section = info["section"]
            if not index and "--Manuscript Draft--" in text:
                section = "cover"
            if section and (section in {"front", "marked", "clean"} or not sections or sections[-1]["role"] != section):
                sections.append({"page": index + 1, "role": section})
            if info.get("legacy_math"):
                legacy_math.append(index + 1)
            stub = (len(text) < 240 and "access/download" in text.casefold() and
                    (section in {"figure", "supplement", "front"} or ";figure;" in text.casefold()))
            if stub and any(pymupdf.Rect(i["bbox"]).get_area() > page.rect.get_area() * .1 for i in page.get_image_info()):
                figure_pages.append(index + 1)
            elif stub:
                placeholders.append(index + 1)
            areas = [] if stub else _image_regions(page, text)
            if any(kind == "formula" for kind, _, _ in areas):
                image_equations.append(index + 1)
            if areas and regions is not None:
                regions[index + 1] = areas
            if info.get("legacy_math") or re.search(r"[∂∑∫⁄]|[_^]\{|\w\s*=\s*[-+(\w]", text):
                math_pages.append(index + 1)
            if (text and len(text) < 100 and areas) or text.count("\ufffd") >= 3:
                sparse.append(index + 1)
            if len(text) > remaining:
                truncated.append(index + 1)
            pages.append({"page": index + 1, "text": text[:remaining]})
            remaining -= min(remaining, len(text))
            if not remaining:
                break
    return pages, {"total_pages": total, "truncated_pages": truncated, "math_pages": math_pages,
                   "document_sections": sections, "margin_numbers_removed": removed, "legacy_math_pages": legacy_math,
                   "figure_only_pages": figure_pages, "attachment_link_pages": placeholders,
                   "formula_image_pages": image_equations, "low_text_pages": sparse,
                   "unindexed_pages": total - len(pages), "extracted_chars": sum(len(page["text"]) for page in pages)}
