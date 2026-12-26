"""SQLite library, original material storage and PDF review operations."""

import json
import math
import re
import sqlite3
import unicodedata
from collections.abc import Mapping
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from uuid import uuid4

import pymupdf as fitz

from . import pdf_reading, revisions
from .mail_source import extract_review_links, validate_review_link
from .storage_imports import PASTED_NOTIFICATION_NAME, collect_uploads, pdf_front_matter


STATUSES = {"inbox", "reviewing", "submitted", "archived"}
MAX_PDF_RENDER_WIDTH = 4096
MAX_PDF_RENDER_HEIGHT = 4608
MAX_PDF_RENDER_PIXELS = 12_000_000
DATE_FIELDS = {"due_date": "截止日期", "reply_due_date": "邀请回复截止日期"}
FIELD_LIMITS = {
    "title": 500,
    "journal": 250,
    "manuscript_number": 100,
    "authors": 2000,
    "affiliations": 8000,
    "doi": 300,
    "due_date": 10,
    "reply_due_date": 10,
    "date_requirements": 2_000,
    "status": 20,
    "abstract": 30_000,
    "keywords": 2000,
    "notes": 100_000,
    "tags": 2_000,
}
FRONT_METADATA_FIELDS = {"authors", "affiliations", "abstract", "keywords"}
AGENT_METADATA_FIELDS = {
    "title", "journal", "manuscript_number", "due_date", "reply_due_date", "date_requirements",
    *FRONT_METADATA_FIELDS,
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS manuscripts (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    journal TEXT NOT NULL DEFAULT '',
    manuscript_number TEXT NOT NULL DEFAULT '',
    authors TEXT NOT NULL DEFAULT '',
    affiliations TEXT NOT NULL DEFAULT '',
    doi TEXT NOT NULL DEFAULT '',
    due_date TEXT NOT NULL DEFAULT '',
    reply_due_date TEXT NOT NULL DEFAULT '',
    date_requirements TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'inbox',
    source TEXT NOT NULL DEFAULT 'manual',
    abstract TEXT NOT NULL DEFAULT '',
    keywords TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    metadata_sources TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY,
    manuscript_id TEXT NOT NULL REFERENCES manuscripts(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    mime TEXT NOT NULL,
    size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    page_count INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'attachment',
    revision INTEGER,
    previous_file_id TEXT REFERENCES files(id) ON DELETE SET NULL,
    UNIQUE (manuscript_id, sha256)
);
CREATE INDEX IF NOT EXISTS files_by_content ON files(sha256);
CREATE TABLE IF NOT EXISTS pages (
    file_id TEXT NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    page INTEGER NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (file_id, page)
);
CREATE TABLE IF NOT EXISTS reading_positions (
    file_id TEXT PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
    page INTEGER NOT NULL CHECK(page >= 1)
);
CREATE TABLE IF NOT EXISTS annotations (
    id TEXT PRIMARY KEY,
    manuscript_id TEXT NOT NULL REFERENCES manuscripts(id) ON DELETE CASCADE,
    file_id TEXT NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    page INTEGER NOT NULL,
    quote TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL DEFAULT '',
    comment_zh TEXT NOT NULL DEFAULT '',
    comment_en TEXT NOT NULL DEFAULT '',
    severity TEXT NOT NULL DEFAULT 'note',
    category TEXT NOT NULL DEFAULT '',
    rects TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS annotations_manuscript ON annotations(manuscript_id);
CREATE INDEX IF NOT EXISTS annotations_file_page ON annotations(file_id, page);
CREATE TABLE IF NOT EXISTS mail_receipts (
    digest TEXT PRIMARY KEY,
    manuscript_id TEXT REFERENCES manuscripts(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS mail_receipts_manuscript ON mail_receipts(manuscript_id);
CREATE TABLE IF NOT EXISTS manuscript_review_links (
    id TEXT PRIMARY KEY,
    manuscript_id TEXT NOT NULL REFERENCES manuscripts(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('pdf', 'submission', 'portal')),
    host TEXT NOT NULL,
    url TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (manuscript_id, kind)
);
CREATE TABLE IF NOT EXISTS review_completions (
    artifact_id TEXT PRIMARY KEY,
    manuscript_id TEXT NOT NULL REFERENCES manuscripts(id) ON DELETE CASCADE,
    source_artifact_id TEXT,
    file_id TEXT,
    model TEXT NOT NULL,
    language TEXT NOT NULL,
    recommendation TEXT NOT NULL,
    markdown TEXT NOT NULL,
    completed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS review_completions_manuscript ON review_completions(manuscript_id);
"""


class FinalReviewChanged(ValueError):
    """The manuscript already has a different adopted review."""


def _timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _identity(value):
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


def _fields(values):
    fields = {}
    for key, maximum in FIELD_LIMITS.items():
        if key not in values:
            continue
        value = values[key]
        if key in {"authors", "affiliations", "keywords", "tags"} and isinstance(value, (list, tuple)):
            value = ("\n" if key == "affiliations" else "; ").join(str(item) for item in value)
        if key in DATE_FIELDS and isinstance(value, date):
            value = value.isoformat()
        value = str(value if value is not None else "").strip().replace("\x00", "")
        if len(value) > maximum:
            raise ValueError(f"字段 {key} 过长，最多 {maximum} 字符。")
        if key == "status" and value not in STATUSES:
            raise ValueError("无效的稿件状态。")
        if key in DATE_FIELDS and value:
            try:
                normalized = date.fromisoformat(value).isoformat()
                if value != normalized:
                    raise ValueError()
            except ValueError as error:
                raise ValueError(f"{DATE_FIELDS[key]}需使用 YYYY-MM-DD 格式。") from error
        fields[key] = value
    return fields


def _agent_fields(values):
    if not isinstance(values, Mapping):
        return {}
    fields = {}
    for key, value in values.items():
        if key not in AGENT_METADATA_FIELDS:
            continue
        items = (key in {"authors", "affiliations", "keywords"} and isinstance(value, (list, tuple))
                 and all(isinstance(item, str) for item in value))
        if not (isinstance(value, str) or items or (key in DATE_FIELDS and isinstance(value, date))):
            continue
        try:
            fields.update(_fields({key: value}))
        except ValueError:
            # One malformed suggestion must not prevent import of the original material.
            continue
    return fields


def _automatic_metadata(files, agent_metadata=None):
    priorities = {"invitation": 0, "pdf": 1, "document": 2}
    values, sources = {}, {}
    ordered = sorted((file for file in files if file.role != "supplement" or file.kind == "invitation"),
                     key=lambda file: priorities.get(file.kind, 3))

    def fill(fields, source):
        for key, value in fields.items():
            if value and key not in values and key in FIELD_LIMITS:
                values[key] = value[:FIELD_LIMITS[key]]
                sources[key] = source

    for item in ordered:
        if item.kind == "pdf":
            front = {key: value for key, value in item.metadata.items() if key in FRONT_METADATA_FIELDS}
            fill(front, "PDF 前置页 · " + item.name)
    for item in ordered:
        if item.kind == "invitation":
            fill(item.metadata, item.name)
    fill(_agent_fields(agent_metadata), f"AI 识别 · {PASTED_NOTIFICATION_NAME}")
    for item in ordered:
        if item.kind != "invitation":
            fill(item.metadata, item.name)
    if not values.get("title"):
        candidate = next((file for kind in ("pdf", "document", "invitation", "archive", "supplement") for file in files if file.kind == kind), None)
        if candidate:
            values["title"] = PurePosixPath(candidate.name).stem[:FIELD_LIMITS["title"]]
            sources["title"] = "文件名 · " + candidate.name
    return values, sources


def _annotation_dict(row):
    value = dict(row)
    value["rects"] = json.loads(value["rects"])
    return value


def _import_review_links(items, supplied):
    links = {link["kind"]: link for link in supplied}
    for item in items:
        for content, subtype in item.notice_bodies:
            for link in extract_review_links(content, subtype=subtype):
                links.setdefault(link["kind"], link)
    return links.values()


def _rectangles(values):
    if not isinstance(values, (tuple, list)) or len(values) > 60:
        raise ValueError("单条批注最多支持 60 个标记区域。")
    rectangles = []
    for rect in values:
        if not isinstance(rect, (tuple, list)) or len(rect) != 4:
            raise ValueError("标记区域需要四个归一化坐标。")
        try:
            x0, y0, x1, y1 = map(float, rect)
        except (TypeError, ValueError) as error:
            raise ValueError("标记区域坐标需为数字。") from error
        if not all(math.isfinite(position) for position in (x0, y0, x1, y1)):
            raise ValueError("标记区域坐标需为有限数。")
        if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
            raise ValueError("标记区域超出页面边界或面积为零。")
        rectangles.append([x0, y0, x1, y1])
    return rectangles


def _quote_text(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _locate_words(words, phrase):
    """Only use a fallback when all plausible word orders point to the same boxes."""
    pattern = re.compile(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)")
    variants = [(words, False), (words, True)]
    logical = sorted(words, key=lambda pair: pair[0][5:8])
    if logical != words:
        variants.extend(((logical, False), (logical, True)))
    found = {}
    for order, (sequence, join) in enumerate(variants):
        parts, spans = [], []
        cursor = 0
        for word, value in sequence:
            if parts:
                previous = spans[-1][0]
                if (join and len(parts[-1]) > 1 and parts[-1][-1] == "-" and parts[-1][-2].isalpha()
                        and value[0].isalpha() and word[5:7] != previous[5:7] and word[0] < previous[0]):
                    parts[-1] = parts[-1][:-1]
                    cursor -= 1
                    spans[-1] = (previous, spans[-1][1], cursor)
                else:
                    parts.append(" ")
                    cursor += 1
            parts.append(value)
            spans.append((word, cursor, cursor + len(value)))
            cursor += len(value)
        matches = list(pattern.finditer("".join(parts)))
        if len(matches) > 1:
            return []
        if matches:
            start, end = matches[0].span()
            boxes = [word for word, left, right in spans if right > start and left < end]
            if order == 0:
                return boxes
            found[frozenset(tuple(word[:4]) for word in boxes)] = boxes
    return next(iter(found.values())) if len(found) == 1 else []


def _page_words(selected):
    words = [(word, _quote_text(word[4])) for word in pdf_reading.reading_words(selected)]
    return [(word, text) for word, text in words if text]


def _quote_boxes(selected, words, phrase):
    boxes = _locate_words(words, phrase)
    # The scientific extractor wraps numeric superscripts in braces. Keep the
    # whole phrase, minus sign and digits, and require a unique word-box match.
    if not boxes and len(phrase) >= 25 and sum(c.isalpha() for c in phrase) >= 12:
        plain = re.sub(r"(?<=[\w)])\^\{([+−–-]?\d{1,3})\}", r"\1", phrase)
        if plain != phrase:
            boxes = _locate_words(words, plain)
    if not boxes and len(phrase) >= 18:
        # A quote selected from a caption often ends at punctuation or the first
        # half of its final word. Keep every number and compare complete words.
        plain = phrase.rstrip(".,:;!?，。；：")
        if plain != phrase:
            boxes = _locate_words(words, plain)
    return _word_rects(selected, boxes)


def _quote_fragment(selected, words, phrase):
    """Offer a visible locator for an already verified quote, never evidence for its validity."""
    tokens = phrase.split()
    if len(tokens) < 8 or len(phrase) > 550:
        return "", []
    # Limit searches to either edge. A reliable prose span often survives
    # when the other end is joined to a superscript citation or a fraction.
    for length in range(min(15, len(tokens)-1), 6, -1):
        for subset in (tokens[:length], tokens[-length:]):
            span = " ".join(subset)
            if len(span) < 32 or sum(c.isalpha() for c in span) < 22 or phrase.count(span) != 1:
                continue
            boxes = _locate_words(words, span)
            if boxes:
                return span, _word_rects(selected, boxes)
    return "", []


def _word_rects(selected, boxes):
    line_boxes = {}
    for word in boxes:
        key = (word[5], word[6])
        box = fitz.Rect(word[:4])
        line_boxes[key] = (line_boxes[key] | box) if key in line_boxes else box
    rectangles = [_normalize_box(selected, box) for box in line_boxes.values()]
    return [box for box in rectangles[:60] if box[0] < box[2] and box[1] < box[3]]


def _reference_boxes(selected, words, item):
    """Locate the source span, or a unique printed object label, never inferred pixels."""
    phrase = _quote_text(item.get("quote") or "")
    if 5 <= len(phrase) <= 550:
        boxes = _quote_boxes(selected, words, phrase)
        if boxes:
            return boxes
    kind = item.get("kind")
    label = (item.get("label") or "").split()
    if kind not in ("figure", "table", "equation") or len(label) != 2:
        return []
    number = re.escape(label[-1].casefold())
    if kind == "equation":
        hits = [w for w, value in words if re.fullmatch(r"\(" + number + r"\)[.,;]?", value)]
        return _word_rects(selected, hits) if len(hits) == 1 else []
    prefix = r"(?:fig(?:ure)?\.?|图)" if kind == "figure" else r"(?:table|表)"
    pattern = re.compile(prefix + number + r"[.:：]?")
    hits = []
    for idx, (w, value) in enumerate(words):
        if pattern.fullmatch(value):
            hits.append([w])
        elif idx+1 < len(words) and re.fullmatch(prefix, value):
            w2, value2 = words[idx+1]
            if w[5:7] == w2[5:7] and pattern.fullmatch(value+value2):
                hits.append([w, w2])
    return _word_rects(selected, hits[0]) if len(hits) == 1 else []


def _normalize_box(page, rectangle):
    display = fitz.Rect(rectangle) * page.rotation_matrix
    bounds = page.rect
    return [
        max(0, min(1, (display.x0 - bounds.x0) / bounds.width)),
        max(0, min(1, (display.y0 - bounds.y0) / bounds.height)),
        max(0, min(1, (display.x1 - bounds.x0) / bounds.width)),
        max(0, min(1, (display.y1 - bounds.y0) / bounds.height)),
    ]


def _display_point(page, x, y):
    bounds = page.rect
    return fitz.Point(bounds.x0 + x * bounds.width, bounds.y0 + y * bounds.height) * page.derotation_matrix


class Storage:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir).resolve()
        self.originals = self.data_dir / "originals"
        self.database = self.data_dir / "library.sqlite3"
        self.originals.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(SCHEMA)
            connection.execute("BEGIN IMMEDIATE")
            for table, fields in (("manuscripts", ("reply_due_date", "date_requirements", "source", "affiliations", "keywords")),
                                  ("annotations", ("comment_zh", "comment_en"))):
                columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
                for name in fields:
                    if name not in columns:
                        default = "manual" if name == "source" else ""
                        connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")
            file_columns = {row["name"] for row in connection.execute("PRAGMA table_info(files)")}
            for name, definition in (
                ("role", "TEXT NOT NULL DEFAULT 'attachment'"), ("revision", "INTEGER"),
                ("previous_file_id", "TEXT REFERENCES files(id) ON DELETE SET NULL"),
            ):
                if name not in file_columns:
                    connection.execute(f"ALTER TABLE files ADD COLUMN {name} {definition}")
            if "role" not in file_columns:
                rows = connection.execute("SELECT id, name, kind FROM files").fetchall()
                connection.executemany(
                    "UPDATE files SET role = ?, revision = ? WHERE id = ?",
                    ((*revisions.describe(row["name"], row["kind"]), row["id"]) for row in rows),
                )
            # Older imports counted encrypted pages before checking the password.
            connection.execute("""
                UPDATE files SET page_count = 0
                WHERE kind = 'pdf' AND page_count > 0 AND NOT EXISTS (
                    SELECT 1 FROM pages WHERE file_id = files.id
                )
            """)
            if "previous_file_id" not in file_columns:
                pending = {}
                for row in connection.execute("SELECT id, manuscript_id FROM files WHERE revision > 0 AND page_count > 0"):
                    pending.setdefault(row["manuscript_id"], {})[row["id"]] = row["id"]
                for manuscript_id, files in pending.items():
                    identity = {"revised": True, "reference": "", "conflict": False}
                    self._save_revision_links(connection, self._manuscript(connection, manuscript_id), files, identity, {})

    @contextmanager
    def _connect(self, *, write=False):
        connection = sqlite3.connect(self.database, timeout=20)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                if write:
                    connection.execute("BEGIN IMMEDIATE")
                yield connection
        finally:
            connection.close()

    def _manuscript(self, connection, manuscript_id):
        row = connection.execute("SELECT * FROM manuscripts WHERE id = ?", (manuscript_id,)).fetchone()
        if not row:
            raise KeyError("稿件不存在。")
        return dict(row)

    def _file(self, connection, file_id):
        row = connection.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
        if not row:
            raise KeyError("文件不存在。")
        return dict(row)

    def list_manuscripts(self, query="", status=""):
        sql = """
            SELECT m.*,
                main.page_count AS main_pages, pos.page AS reading_page,
                (SELECT COUNT(*) FROM files f WHERE f.manuscript_id = m.id) AS file_count,
                (SELECT COUNT(*) FROM annotations a WHERE a.manuscript_id = m.id) AS annotation_count,
                EXISTS (SELECT 1 FROM review_completions c WHERE c.manuscript_id = m.id) AS has_final_review,
                (m.source = 'mail' OR EXISTS (
                    SELECT 1 FROM mail_receipts r WHERE r.manuscript_id = m.id
                ) OR EXISTS (
                    SELECT 1 FROM manuscript_review_links l WHERE l.manuscript_id = m.id
                ) OR EXISTS (
                    SELECT 1 FROM files f WHERE f.manuscript_id = m.id AND f.kind = 'invitation'
                )) AND NOT EXISTS (
                    SELECT 1 FROM files f WHERE f.manuscript_id = m.id AND f.kind = 'pdf' AND f.role = 'main' AND f.page_count > 0
                ) AS awaiting_pdf
            FROM manuscripts m
            LEFT JOIN files main ON main.id = (
                SELECT f.id FROM files f WHERE f.manuscript_id = m.id
                    AND f.kind = 'pdf' AND f.role = 'main' AND f.page_count > 0
                ORDER BY f.revision DESC, f.created_at DESC, f.rowid DESC LIMIT 1
            )
            LEFT JOIN reading_positions pos ON pos.file_id = main.id
            WHERE (? = '' OR m.status = ?)
                AND (? = '' OR instr(lower(m.title || ' ' || m.journal || ' ' || m.manuscript_number
                     || ' ' || m.authors || ' ' || m.affiliations || ' ' || m.keywords
                     || ' ' || m.doi || ' ' || m.tags), lower(?)) > 0)
            ORDER BY m.updated_at DESC, m.rowid DESC
        """
        with self._connect() as connection:
            rows = connection.execute(sql, (status, status, query, query)).fetchall()
        result = []
        for row in rows:
            value = dict(row)
            value["metadata_sources"] = json.loads(value["metadata_sources"])
            value["awaiting_pdf"] = bool(value["awaiting_pdf"])
            value["has_final_review"] = bool(value["has_final_review"])
            result.append(value)
        return result

    def get_manuscript(self, manuscript_id):
        with self._connect() as connection:
            connection.execute("BEGIN")
            manuscript = self._manuscript(connection, manuscript_id)
            files = [dict(row) for row in connection.execute("""
                SELECT f.*, p.page AS reading_page FROM files f
                LEFT JOIN reading_positions p ON f.id = p.file_id
                WHERE f.manuscript_id = ? ORDER BY f.rowid
            """, (manuscript_id,))]
            annotations = [_annotation_dict(row) for row in connection.execute("SELECT * FROM annotations WHERE manuscript_id = ? ORDER BY page, rowid", (manuscript_id,))]
            from_mail = bool(connection.execute("SELECT 1 FROM mail_receipts WHERE manuscript_id = ?", (manuscript_id,)).fetchone())
            links = [dict(row) for row in connection.execute("""
                SELECT id, kind, host FROM manuscript_review_links WHERE manuscript_id = ?
                ORDER BY CASE kind WHEN 'submission' THEN 0 WHEN 'pdf' THEN 1 ELSE 2 END
            """, (manuscript_id,))]
            completions = [dict(row) for row in connection.execute("""
                SELECT artifact_id, source_artifact_id, completed_at, language, model, recommendation
                FROM review_completions WHERE manuscript_id = ? ORDER BY rowid DESC
            """, (manuscript_id,))]
        manuscript["metadata_sources"] = json.loads(manuscript["metadata_sources"])
        manuscript["files"] = files
        manuscript["annotations"] = annotations
        manuscript["file_count"] = len(files)
        manuscript["review_links"] = links
        manuscript["final_review"] = completions[0] if completions else None
        manuscript["final_review_history"] = completions
        has_notice = bool(links) or from_mail or manuscript["source"] == "mail" or any(
            file["kind"] == "invitation" for file in files
        )
        manuscript["awaiting_pdf"] = has_notice and not any(
            file["kind"] == "pdf" and file["role"] == "main" and file["page_count"] > 0 for file in files
        )
        manuscript["annotation_count"] = len(annotations)
        manuscript["import_warnings"] = [f"{file['name']} · {message}" for file in files for message in file["error"].splitlines()]
        return manuscript

    def complete_review(self, manuscript_id, source, markdown, previous_final_artifact_id):
        source_id = source["id"] if source else None
        recommendation = str(source["data"].get("recommendation") or "") if source else ""
        with self._connect(write=True) as connection:
            manuscript = self._manuscript(connection, manuscript_id)
            stamp = _timestamp()
            current = connection.execute("""
                SELECT artifact_id, source_artifact_id, recommendation, markdown FROM review_completions
                WHERE manuscript_id = ? ORDER BY rowid DESC LIMIT 1
            """, (manuscript_id,)).fetchone()
            same_review = current is not None and (
                current["source_artifact_id"], current["markdown"], current["recommendation"]
            ) == (source_id, markdown, recommendation)
            if not same_review:
                current_id = current["artifact_id"] if current else None
                if current_id != previous_final_artifact_id:
                    raise FinalReviewChanged("采用版本已变更。请刷新稿件后重新确认。")
                connection.execute("""
                    INSERT INTO review_completions (artifact_id, manuscript_id, source_artifact_id, file_id,
                        model, language, recommendation, markdown, completed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (uuid4().hex, manuscript_id, source_id, source["file_id"] if source else None,
                      source["model"] if source else "", source["language"] if source else "",
                      recommendation, markdown, stamp))
            if not same_review or manuscript["status"] != "submitted":
                connection.execute("UPDATE manuscripts SET status = 'submitted', updated_at = ? WHERE id = ?",
                                   (stamp, manuscript_id))

    def final_review_artifact(self, artifact_id):
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM review_completions WHERE artifact_id = ?", (artifact_id,)).fetchone()
        if row is None:
            raise KeyError("找不到成果")
        return {"id": row["artifact_id"], "manuscript_id": row["manuscript_id"], "file_id": row["file_id"],
                "kind": "final_review", "model": row["model"], "language": row["language"],
                "source_artifact_id": row["source_artifact_id"],
                "created_at": row["completed_at"], "updated_at": row["completed_at"],
                "data": {"markdown": row["markdown"], "recommendation": row["recommendation"]}}

    def _manuscript_files(self, connection, manuscript_id):
        return [dict(row) for row in connection.execute(
            "SELECT * FROM files WHERE manuscript_id = ? ORDER BY rowid", (manuscript_id,),
        )]

    def _import_matches(self, connection, identity):
        if not identity["has_items"] or identity["conflict"]:
            return []
        hashes = identity["main_hashes"] | identity["notice_hashes"]
        rules, params = [], []
        if hashes:
            rules.append("sha256 IN (" + ",".join("?" for _ in hashes) + ")")
            params.extend(hashes)
        if identity["revised"]:
            rules.append("role = 'main'")
        grouped_files = {}
        if rules:
            sql = "SELECT manuscript_id, name, role, kind, sha256 FROM files WHERE " + " OR ".join(rules)
            for row in connection.execute(sql, params):
                grouped_files.setdefault(row["manuscript_id"], []).append(row)
        if not grouped_files and not identity["reference"] and not identity["revised"]:
            return []
        matches = []
        for record in connection.execute("""
            SELECT id, title, manuscript_number, journal, status, updated_at
            FROM manuscripts ORDER BY updated_at DESC, id
        """):
            reason = revisions.match_reason(identity, record, grouped_files.get(record["id"], ()))
            if reason:
                matches.append({**record, "reason": reason})
        return matches

    def import_preview(self, fields, uploads, roles=None, manuscript_id=""):
        items = collect_uploads(uploads, preview=True)
        revisions.apply_roles(items, roles or {})
        identity = revisions.import_identity(items, _fields(fields))
        with self._connect() as connection:
            connection.execute("BEGIN")
            matches = self._import_matches(connection, identity)
            match = self._manuscript(connection, manuscript_id) if manuscript_id else (matches[0] if len(matches) == 1 else None)
            existing = self._manuscript_files(connection, match["id"]) if match else []
        warnings = []
        if identity["conflict"] or (len(identity["main_hashes"]) > 1 and not identity["revised"]):
            warnings.append("一次导入只建立一条记录。检测到多份主稿或不同稿号，请分篇导入，或把回复信、附录等标为补充材料。")
        elif identity["revised"] and not matches and not match:
            warnings.append("未找到可确认的旧稿记录，可新建独立稿件，或从已有稿件详情添加材料。")
        if match and revisions.conflicting_reference(identity, match):
            warnings.append("新材料中的稿号与目标稿件不一致。请更换目标稿件或新建独立稿件。")
        if manuscript_id and any(candidate["id"] != manuscript_id and candidate["reason"] == "same_main" for candidate in matches):
            warnings.append("其他稿件中已有内容完全相同的主稿，请核对所选记录。")
        stored_hashes = {file["sha256"] for file in existing}
        batch_hashes = {item.sha256 for item in items}
        if len(batch_hashes) < len(items):
            warnings.append("本批材料中有内容相同的文件，只保留第一份及其用途。")
        if manuscript_id and (already_stored := len(batch_hashes & stored_hashes)):
            warnings.append(f"该稿件已保存 {already_stored} 份相同内容，导入时会跳过相应文件，保留原文件名与用途。")
        files = []
        for item in items:
            if item.key == "notice":
                continue
            fields = {"key": item.key, "name": item.name, "kind": item.kind, "role": item.role,
                      "revision": item.revision, "page_count": item.page_count}
            verified, choices = (revisions.predecessors(fields, match, existing, identity, allow_choice=bool(manuscript_id))
                                 if match and item.sha256 not in stored_hashes else ([], []))
            previous = revisions.suggested_previous(verified)
            files.append({
                **fields,
                "previous_file_id": previous["id"] if previous else None,
                "previous_file_name": previous["name"] if previous else "",
                "previous_files": [{key: file[key] for key in ("id", "name", "revision")} for file in choices],
            })
            warnings.extend(f"{item.name} · {message}" for message in item.warnings)
        return {"files": files, "match": {key: match[key] for key in ("id", "title", "manuscript_number", "journal")} if match else None,
                "matches": matches, "warnings": warnings}

    def _write_originals(self, connection, manuscript_id, items, written):
        skipped = 0
        files = {}
        for item in items:
            digest = item.sha256
            existing = connection.execute("SELECT id FROM files WHERE manuscript_id = ? AND sha256 = ?", (manuscript_id, digest)).fetchone()
            if existing:
                files[item.key] = existing["id"]
                skipped += 1
                continue
            file_id = uuid4().hex
            original = self.originals / file_id
            with original.open("xb") as stream:
                written.append(original)
                stream.write(item.body)
            connection.execute(
                """INSERT INTO files (id, manuscript_id, name, kind, mime, size, sha256,
                       page_count, error, created_at, role, revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (file_id, manuscript_id, item.name, item.kind, item.mime, len(item.body), digest,
                 item.page_count, "\n".join(item.warnings), _timestamp(), item.role, item.revision),
            )
            files[item.key] = file_id
            connection.executemany("INSERT INTO pages VALUES (?, ?, ?)", ((file_id, page, text) for page, text in item.pages))
        return skipped, files

    def _save_revision_links(self, connection, record, files, identity, choices, *, allow_choice=False):
        if not identity["revised"] and not choices:
            return set()
        if any(key not in files for key in choices):
            raise ValueError("对照版本与当前文件选择不一致，请重新预览。")
        stored = self._manuscript_files(connection, record["id"])
        by_id = {file["id"]: file for file in stored}
        linked = set()
        for key, file_id in files.items():
            current = by_id[file_id]
            chosen_id = choices.get(key)
            if current["previous_file_id"] and not chosen_id:
                continue
            verified, available = revisions.predecessors(current, record, stored, identity, allow_choice=allow_choice)
            previous = revisions.suggested_previous(verified)
            if chosen_id:
                previous = next((file for file in available if file["id"] == chosen_id), None)
                if not previous:
                    raise ValueError("选定的对照主稿已更改、不是更早的版本，或不属于此稿件。请重新预览。")
            if previous:
                connection.execute("UPDATE files SET previous_file_id = ? WHERE id = ?", (previous["id"], file_id))
                linked.add(file_id)
        return linked

    def _save_manuscript(self, connection, manuscript_id, updates, sources):
        updates = {**updates, "metadata_sources": json.dumps(sources, ensure_ascii=False), "updated_at": _timestamp()}
        columns = ", ".join(f"{key} = ?" for key in updates)
        connection.execute(f"UPDATE manuscripts SET {columns} WHERE id = ?", (*updates.values(), manuscript_id))

    def _save_review_links(self, connection, manuscript_id, review_links, *, refresh=True):
        changes = 0
        for candidate in review_links:
            kind = candidate.get("kind")
            if kind not in {"pdf", "submission", "portal"}:
                continue
            url = validate_review_link(candidate.get("url"), kind=kind)
            if not url:
                continue
            changes += connection.execute("""
                INSERT INTO manuscript_review_links VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (manuscript_id, kind) DO UPDATE SET
                    host = excluded.host, url = excluded.url, updated_at = excluded.updated_at
                WHERE ? AND manuscript_review_links.url != excluded.url
            """, (uuid4().hex, manuscript_id, kind, urlsplit(url).hostname, url, _timestamp(), refresh)).rowcount
        return changes

    def review_link(self, manuscript_id, link_id):
        with self._connect() as connection:
            row = connection.execute("""
                SELECT kind, url FROM manuscript_review_links WHERE manuscript_id = ? AND id = ?
            """, (manuscript_id, link_id)).fetchone()
        if row and (url := validate_review_link(row["url"], kind=row["kind"])):
            return url
        raise KeyError("取稿链接不存在。")

    def create_manuscript(self, fields=None, uploads=(), agent_metadata=None, review_links=(), *,
                          roles=None, confirmed_match_id="", previous_file_ids=None):
        manual = _fields(fields or {})
        items = collect_uploads(uploads)
        revisions.apply_roles(items, roles or {})
        identity = revisions.import_identity(items, manual, _agent_fields(agent_metadata))
        if confirmed_match_id:
            return self._add_items(confirmed_match_id, items, agent_metadata, review_links, identity,
                                   previous_file_ids or {}, confirm_match=True, manual=manual)
        review_links = _import_review_links(items, review_links)
        updates, sources = _automatic_metadata(items, agent_metadata)
        for key, value in manual.items():
            if value:
                updates[key] = value
                sources[key] = "手动填写"
        updates.setdefault("title", "未命名稿件")
        manuscript_id = uuid4().hex
        written = []
        try:
            with self._connect(write=True) as connection:
                now = _timestamp()
                connection.execute("INSERT INTO manuscripts (id, created_at, updated_at) VALUES (?, ?, ?)", (manuscript_id, now, now))
                self._save_manuscript(connection, manuscript_id, updates, sources)
                self._save_review_links(connection, manuscript_id, review_links)
                skipped, files = self._write_originals(connection, manuscript_id, items, written)
                self._save_revision_links(connection, self._manuscript(connection, manuscript_id),
                                          files, identity, previous_file_ids or {})
        except BaseException:
            for original in written:
                original.unlink(missing_ok=True)
            raise
        return {**self.get_manuscript(manuscript_id), "import_skipped": skipped}

    def import_mail(self, digest, values, review_links=()):
        fields = {key: value for key, value in _agent_fields(values).items() if value}
        number = _identity(fields.get("manuscript_number"))
        title = _identity(fields.get("title"))
        journal = _identity(fields.get("journal"))
        if not fields or not (number or title):
            return "ignored", None

        with self._connect(write=True) as connection:
            receipt = connection.execute("SELECT manuscript_id FROM mail_receipts WHERE digest = ?", (digest,)).fetchone()
            if receipt is not None:
                manuscript_id = receipt["manuscript_id"]
                if manuscript_id and self._save_review_links(connection, manuscript_id, review_links, refresh=False):
                    connection.execute("UPDATE manuscripts SET updated_at = ? WHERE id = ?", (_timestamp(), manuscript_id))
                    return "updated", manuscript_id
                return "duplicate", manuscript_id
            matches = []
            for row in connection.execute("SELECT * FROM manuscripts"):
                stored_number = _identity(row["manuscript_number"])
                stored_journal = _identity(row["journal"])
                if journal and stored_journal and journal != stored_journal:
                    continue
                if number and stored_number:
                    if number == stored_number:
                        matches.append((2, journal == stored_journal, dict(row)))
                elif title and title == _identity(row["title"]):
                    matches.append((1, journal == stored_journal, dict(row)))
            matches.sort(key=lambda match: match[:2], reverse=True)
            if len(matches) > 1 and matches[0][:2] == matches[1][:2]:
                return "ignored", None

            if matches:
                current = matches[0][2]
                manuscript_id = current["id"]
                sources = json.loads(current["metadata_sources"])
                updates = {
                    key: value for key, value in fields.items()
                    if (not current[key] and sources.get(key) != "手动填写")
                    or (key == "title" and sources.get(key) == "邮箱订阅 · 稿号")
                }
                outcome = "updated" if updates else "duplicate"
            else:
                manuscript_id, stamp = uuid4().hex, _timestamp()
                connection.execute(
                    "INSERT INTO manuscripts (id, source, created_at, updated_at) VALUES (?, 'mail', ?, ?)",
                    (manuscript_id, stamp, stamp),
                )
                updates = fields
                sources = {}
                outcome = "created"

            links_saved = self._save_review_links(connection, manuscript_id, review_links)
            if updates or links_saved:
                sources.update(dict.fromkeys(updates, "邮箱订阅"))
                if outcome == "created" and "title" not in updates:
                    updates["title"] = updates["manuscript_number"]
                    sources["title"] = "邮箱订阅 · 稿号"
                self._save_manuscript(connection, manuscript_id, updates, sources)
                outcome = "updated" if outcome == "duplicate" else outcome
            connection.execute("INSERT INTO mail_receipts VALUES (?, ?)", (digest, manuscript_id))
            return outcome, manuscript_id

    def mail_pdf_needed(self, manuscript_id):
        with self._connect() as connection:
            return bool(connection.execute("""
                SELECT 1 FROM manuscripts m WHERE m.id = ? AND NOT EXISTS (
                    SELECT 1 FROM files f WHERE f.manuscript_id = m.id AND f.kind = 'pdf' AND f.role = 'main' AND f.page_count > 0
                )
            """, (manuscript_id,)).fetchone())

    def extract_manuscript_front_matter(self, manuscript_id, file_id=None):
        with self._connect() as connection:
            self._manuscript(connection, manuscript_id)
            if file_id:
                file = self._file(connection, file_id)
                if file["manuscript_id"] != manuscript_id:
                    raise KeyError("该 PDF 不属于当前稿件。")
            else:
                row = connection.execute("""
                    SELECT * FROM files WHERE manuscript_id = ? AND kind = 'pdf' AND role = 'main' AND page_count > 0
                    ORDER BY revision DESC, rowid DESC LIMIT 1
                """, (manuscript_id,)).fetchone()
                file = dict(row) if row else None
        if not file or file["kind"] != "pdf":
            raise ValueError("请先添加带可提取文字的稿件 PDF。")
        with self._pdf(file["id"]) as document:
            found = pdf_front_matter(document)
        fields = _agent_fields({key: value for key, value in found.items() if key in FRONT_METADATA_FIELDS})
        sources = dict.fromkeys(fields, "PDF 前置页 · " + file["name"])
        return {"fields": fields, "sources": sources}

    def add_mail_pdf(self, manuscript_id, name, body):
        return self.add_uploads(manuscript_id, [(name, body)], only_if_missing_pdf=True) is not None

    def add_uploads(self, manuscript_id, uploads, agent_metadata=None, review_links=(), *,
                    only_if_missing_pdf=False, roles=None, previous_file_ids=None):
        items = collect_uploads(uploads)
        revisions.apply_roles(items, roles or {})
        identity = revisions.import_identity(items, suggested=_agent_fields(agent_metadata))
        return self._add_items(manuscript_id, items, agent_metadata, review_links, identity, previous_file_ids or {},
                               only_if_missing_pdf=only_if_missing_pdf)

    def _add_items(self, manuscript_id, items, agent_metadata, review_links, identity, previous_file_ids, *,
                   only_if_missing_pdf=False, confirm_match=False, manual=None):
        if only_if_missing_pdf and not (len(items) == 1 and items[0].kind == "pdf" and items[0].role == "main" and items[0].pages):
            return None
        review_links = _import_review_links(items, review_links)
        automatic, automatic_sources = _automatic_metadata(items, agent_metadata)
        for key, value in (manual or {}).items():
            if value and key in AGENT_METADATA_FIELDS:
                automatic[key] = value
                automatic_sources[key] = "手动填写"
        written = []
        try:
            with self._connect(write=True) as connection:
                current = self._manuscript(connection, manuscript_id)
                if identity["revised"] and (identity["conflict"] or revisions.conflicting_reference(identity, current)):
                    raise ValueError("修回稿中有不同的文件名或稿号，无法加入这条记录。请核对后拆分导入。")
                if confirm_match and not revisions.match_reason(identity, current, self._manuscript_files(connection, manuscript_id)):
                    raise ValueError("这条记录与当前材料不再匹配，请重新预览后确认。")
                if only_if_missing_pdf and connection.execute(
                    "SELECT 1 FROM files WHERE manuscript_id = ? AND kind = 'pdf' AND role = 'main' AND page_count > 0",
                    (manuscript_id,),
                ).fetchone():
                    return None
                sources = json.loads(current["metadata_sources"])
                updates = {}
                invitations = {row["name"] for row in connection.execute(
                    "SELECT name FROM files WHERE manuscript_id = ? AND kind = 'invitation'", (manuscript_id,)
                )}
                for key, value in automatic.items():
                    source = sources.get(key, "")
                    missing = not current[key] and source != "手动填写"
                    fallback_title = key == "title" and current[key] == "未命名稿件" and source != "手动填写"
                    inferred_title = (key == "title" and (source.startswith("文件名 · ") or source == "邮箱订阅 · 稿号")
                                      and not automatic_sources[key].startswith("文件名 · "))
                    pdf_replaces_notice = (key in FRONT_METADATA_FIELDS and automatic_sources[key].startswith("PDF 前置页 · ")
                                           and (source in invitations or source == "邮箱订阅" or source.startswith("AI 识别 · ")))
                    if missing or fallback_title or inferred_title or pdf_replaces_notice:
                        updates[key] = value
                        sources[key] = automatic_sources[key]
                skipped, files = self._write_originals(connection, manuscript_id, items, written)
                new_ids = {original.name for original in written}
                new_files = {key: file_id for key, file_id in files.items() if file_id in new_ids}
                linked = self._save_revision_links(connection, current, new_files, identity, previous_file_ids, allow_choice=True)
                if current["status"] == "submitted" and any(original.name in linked for original in written):
                    updates["status"] = "reviewing"
                    sources["status"] = "修回稿导入"
                links_saved = self._save_review_links(connection, manuscript_id, review_links)
                if written or updates or links_saved:
                    self._save_manuscript(connection, manuscript_id, updates, sources)
        except BaseException:
            for original in written:
                original.unlink(missing_ok=True)
            raise
        return {**self.get_manuscript(manuscript_id), "import_skipped": skipped}

    def update_manuscript(self, manuscript_id, fields):
        updates = _fields(fields)
        if "title" in updates and not updates["title"]:
            updates["title"] = "未命名稿件"
        with self._connect(write=True) as connection:
            current = self._manuscript(connection, manuscript_id)
            sources = json.loads(current["metadata_sources"])
            sources.update(dict.fromkeys(updates, "手动填写"))
            self._save_manuscript(connection, manuscript_id, updates, sources)
        return self.get_manuscript(manuscript_id)

    def delete_manuscript(self, manuscript_id):
        with self._connect(write=True) as connection:
            self._manuscript(connection, manuscript_id)
            files = connection.execute("SELECT id FROM files WHERE manuscript_id = ?", (manuscript_id,)).fetchall()
            connection.execute("DELETE FROM manuscripts WHERE id = ?", (manuscript_id,))
        for file in files:
            (self.originals / file["id"]).unlink(missing_ok=True)

    def get_file(self, file_id):
        with self._connect() as connection:
            return self._file(connection, file_id)

    def get_previous_revision(self, file_id):
        with self._connect() as connection:
            current = self._file(connection, file_id)
            previous_id = current["previous_file_id"]
            if not previous_id:
                return None
            previous = self._file(connection, previous_id)
            if (previous["manuscript_id"] == current["manuscript_id"] and previous["role"] == "main"
                    and previous["page_count"] and previous["revision"] is not None
                    and current["revision"] is not None and previous["revision"] < current["revision"]):
                return previous
        return None

    def file_path(self, file):
        file_id = file.get("id") if isinstance(file, dict) else self.get_file(file)["id"]
        if not isinstance(file_id, str) or not re.fullmatch(r"[0-9a-f]{32}", file_id):
            raise KeyError("文件不存在。")
        original = self.originals / file_id
        if not original.is_file():
            raise KeyError("本地原件不存在。")
        return original

    def delete_file(self, manuscript_id, file_id):
        with self._connect(write=True) as connection:
            file = self._file(connection, file_id)
            if file["manuscript_id"] != manuscript_id:
                raise KeyError("该稿件没有此文件。")
            connection.execute("DELETE FROM files WHERE id = ?", (file_id,))
            connection.execute("UPDATE manuscripts SET updated_at = ? WHERE id = ?", (_timestamp(), manuscript_id))
        (self.originals / file_id).unlink(missing_ok=True)

    def save_reading_page(self, file_id, page):
        # Reading should not reorder the library or change manuscript metadata.
        with self._connect(write=True) as connection:
            file = self._file(connection, file_id)
            if file["kind"] != "pdf" or not 1 <= page <= file["page_count"]:
                raise ValueError("页码超出 PDF 范围。")
            connection.execute("""
                INSERT INTO reading_positions(file_id, page) VALUES (?, ?)
                ON CONFLICT(file_id) DO UPDATE SET page = excluded.page
            """, (file_id, page))

    def search_pdf(self, file_id, query):
        """One excerpt per matching page, using only the locally extracted text."""
        pattern = re.compile(re.escape(query), re.IGNORECASE)
        hits = []
        readable = 0
        with self._connect() as connection:
            file = self._file(connection, file_id)
            if file["kind"] != "pdf" or not file["page_count"]:
                raise ValueError("请选择可阅读的 PDF。")
            for row in connection.execute("SELECT page, text FROM pages WHERE file_id = ? ORDER BY page", (file_id,)):
                text = " ".join(row["text"].split())
                readable += bool(text)
                match = pattern.search(text)
                if match:
                    start, end = match.span()
                    hits.append({"page": row["page"], "before": text[max(0, start-48):start],
                                 "match": match.group(), "after": text[end:end+85]})
        return {"pages": hits, "text_pages": readable, "total_pages": file["page_count"]}

    def search_boxes(self, file_id, page, query):
        with self._pdf(file_id) as document:
            selected = self._pdf_page(document, page)
            return [_normalize_box(selected, box) for box in selected.search_for(query)[:200]]

    def get_pages(self, file_id):
        with self._connect() as connection:
            self._file(connection, file_id)
            return [dict(row) for row in connection.execute("SELECT page, text FROM pages WHERE file_id = ? ORDER BY page", (file_id,))]

    def get_page(self, file_id, page):
        with self._connect() as connection:
            self._file(connection, file_id)
            row = connection.execute("SELECT page, text FROM pages WHERE file_id = ? AND page = ?", (file_id, page)).fetchone()
        if row is None:
            raise KeyError("找不到该页")
        return dict(row)

    def _annotation_fields(self, connection, manuscript_id, fields, previous=None):
        values = {**(previous or {}), **fields}
        if previous and "comment" in fields and fields["comment"] != previous["comment"]:
            for language_field in ("comment_zh", "comment_en"):
                if language_field not in fields:
                    values[language_field] = ""
        file_id = values.get("file_id")
        file = self._file(connection, file_id)
        if file["manuscript_id"] != manuscript_id:
            raise KeyError("该稿件没有此文件。")
        if file["kind"] != "pdf":
            raise ValueError("请选择需要标记的 PDF 文件。")
        try:
            raw_page = values.get("page", 1)
            page = int(raw_page)
            if isinstance(raw_page, float) and raw_page != page:
                raise ValueError()
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("PDF 页码需为整数。") from error
        if not 1 <= page <= file["page_count"]:
            raise ValueError("批注页码超出 PDF 范围。")
        result = {"file_id": file_id, "page": page}
        for key, default, limit in [("quote", "", 2_000), ("comment", "", 12_000), ("comment_zh", "", 12_000),
                                    ("comment_en", "", 12_000), ("severity", "note", 30), ("category", "", 100), ("source", "manual", 40)]:
            value = str(values.get(key) or default).strip().replace("\x00", "")
            result[key] = value[:limit]
        rects = _rectangles(values.get("rects", []))
        if not (result["quote"] or result["comment"] or rects):
            raise ValueError("请填写批注内容、原文引句或标出区域。")
        result["rects"] = json.dumps(rects, separators=(",", ":"))
        return result

    def add_annotations(self, manuscript_id, fields_list, *, inserted_only=False):
        saved = []
        changed = False
        with self._connect(write=True) as connection:
            self._manuscript(connection, manuscript_id)
            for fields in fields_list:
                values = self._annotation_fields(connection, manuscript_id, fields)
                if values["source"] != "manual":
                    duplicate = connection.execute(
                        "SELECT * FROM annotations WHERE file_id = ? AND page = ? AND source = ? AND quote = ? AND comment = ?",
                        (values["file_id"], values["page"], values["source"], values["quote"], values["comment"]),
                    ).fetchone()
                    if duplicate:
                        if not inserted_only:
                            saved.append(_annotation_dict(duplicate))
                        continue
                now = _timestamp()
                row = {"id": uuid4().hex, "manuscript_id": manuscript_id, **values, "created_at": now, "updated_at": now}
                columns = ", ".join(row)
                params = ", ".join("?" for _ in row)
                connection.execute(f"INSERT INTO annotations ({columns}) VALUES ({params})", tuple(row.values()))
                saved.append(_annotation_dict(row))
                changed = True
            if changed:
                connection.execute("UPDATE manuscripts SET updated_at = ? WHERE id = ?", (_timestamp(), manuscript_id))
        return saved

    def add_annotation(self, manuscript_id, fields):
        return self.add_annotations(manuscript_id, [fields])[0]

    def update_annotation(self, manuscript_id, annotation_id, fields):
        with self._connect(write=True) as connection:
            row = connection.execute("SELECT * FROM annotations WHERE id = ? AND manuscript_id = ?", (annotation_id, manuscript_id)).fetchone()
            if not row:
                raise KeyError("该稿件没有此批注。")
            previous = _annotation_dict(row)
            values = self._annotation_fields(connection, manuscript_id, fields, previous)
            values["updated_at"] = now = _timestamp()
            assignments = ", ".join(f"{key} = ?" for key in values)
            connection.execute(f"UPDATE annotations SET {assignments} WHERE id = ?", (*values.values(), annotation_id))
            connection.execute("UPDATE manuscripts SET updated_at = ? WHERE id = ?", (now, manuscript_id))
        return _annotation_dict({**previous, **values})

    def delete_annotation(self, manuscript_id, annotation_id):
        with self._connect(write=True) as connection:
            cursor = connection.execute("DELETE FROM annotations WHERE id = ? AND manuscript_id = ?", (annotation_id, manuscript_id))
            if not cursor.rowcount:
                raise KeyError("该稿件没有此批注。")
            connection.execute("UPDATE manuscripts SET updated_at = ? WHERE id = ?", (_timestamp(), manuscript_id))

    def delete_annotations(self, manuscript_id, annotation_ids):
        if not annotation_ids:
            return
        with self._connect(write=True) as connection:
            deleted = connection.executemany(
                "DELETE FROM annotations WHERE id = ? AND manuscript_id = ?",
                ((annotation_id, manuscript_id) for annotation_id in annotation_ids),
            )
            if deleted.rowcount:
                connection.execute("UPDATE manuscripts SET updated_at = ? WHERE id = ?", (_timestamp(), manuscript_id))

    @contextmanager
    def _pdf(self, file_id):
        file = self.get_file(file_id)
        if file["kind"] != "pdf":
            raise ValueError("请选择 PDF 文件。")
        try:
            document = fitz.open(self.file_path(file), filetype="pdf")
        except (fitz.FileDataError, RuntimeError) as error:
            raise ValueError("无法打开 PDF 原件。") from error
        with document:
            if document.needs_pass:
                raise ValueError("PDF 需要密码。请导入已解锁的副本。")
            yield document

    def _pdf_page(self, document, page):
        if not 1 <= page <= document.page_count:
            raise ValueError("页码超出 PDF 范围。")
        return document[page - 1]

    def pdf_layout(self, file_id, start, limit):
        with self._pdf(file_id) as document:
            pages = []
            for index in range(start - 1, min(start + limit - 1, document.page_count)):
                bounds = document[index].rect
                if bounds.is_valid and not bounds.is_empty:
                    pages.append({"page": index + 1, "width": bounds.width, "height": bounds.height})
            return {"page_count": document.page_count, "pages": pages}

    def render_pdf(self, file_id, page, scale=1.5, width=None):
        if not isinstance(scale, (int, float)) or not math.isfinite(scale) or scale <= 0:
            raise ValueError("PDF 缩放比例无效。")
        if width is not None and (type(width) is not int or not 64 <= width <= MAX_PDF_RENDER_WIDTH):
            raise ValueError("PDF 预览宽度无效。")
        with self._pdf(file_id) as document:
            selected = self._pdf_page(document, page)
            bounds = selected.rect
            if not bounds.is_valid or bounds.is_empty:
                raise ValueError("PDF 页面的尺寸无效。")
            if width is None:
                scale = min(scale, 3, 1900 / bounds.width, 2400 / bounds.height)
            else:
                scale = min(width / bounds.width, MAX_PDF_RENDER_HEIGHT / bounds.height,
                            math.sqrt(MAX_PDF_RENDER_PIXELS / (bounds.width * bounds.height)))
            return selected.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).tobytes("png")

    def pdf_text(self, file_id, page):
        """Return positioned words for optional text selection over the rendered page."""
        with self._pdf(file_id) as document:
            selected = self._pdf_page(document, page)
            words = []
            for word in selected.get_text("words", sort=True)[:12_000]:
                rect = _normalize_box(selected, word[:4])
                if rect[0] < rect[2] and rect[1] < rect[3]:
                    words.append({"text": word[4], "rect": rect, "block": word[5], "line": word[6]})
            return {"page": page, "rotation": selected.rotation, "words": words}

    def locate_quote(self, file_id, page, quote):
        if not isinstance(quote, str):
            raise ValueError("原文引句需为文本。")
        phrase = _quote_text(quote)
        if len(phrase) < 5 or len(phrase) > 2_000:
            return []
        with self._pdf(file_id) as document:
            selected = self._pdf_page(document, page)
            return _quote_boxes(selected, _page_words(selected), phrase)

    def locate_fragment(self, file_id, page, quote):
        with self._pdf(file_id) as document:
            selected = self._pdf_page(document, page)
            return _quote_fragment(selected, _page_words(selected), _quote_text(quote))

    def locate_candidates(self, file_id, items):
        """One PDF open for historical candidates, reusing the word list for a page."""
        with self._pdf(file_id) as document:
            page = None
            for item in sorted(items, key=lambda x: x["page"]):
                if page != item["page"]:
                    page = item["page"]
                    selected = self._pdf_page(document, page)
                    words = _page_words(selected)
                if item.get("kind") in ("support", "continuation", "equation", "figure", "table", "method", "claim"):
                    item["rects"] = _reference_boxes(selected, words, item)
                else:
                    quote = _quote_text(item.get("quote") or "")
                    item["rects"] = _quote_boxes(selected, words, quote) if 5 <= len(quote) <= 2000 else []

    def annotated_pdf(self, file_id, annotations):
        colors = {
            "critical": (0.96, 0.36, 0.41),
            "major": (1.0, 0.66, 0.22),
            "minor": (0.36, 0.69, 0.95),
            "note": (0.39, 0.78, 0.63),
        }
        with self._pdf(file_id) as document:
            note_offsets = {}
            for annotation in annotations:
                if annotation.get("file_id", file_id) != file_id:
                    continue
                page = self._pdf_page(document, annotation["page"])
                rectangles = annotation.get("rects") or []
                content = annotation.get("comment") or annotation.get("quote") or "区域批注"
                if rectangles:
                    quads = []
                    for x0, y0, x1, y1 in rectangles:
                        points = [_display_point(page, x, y) for x, y in [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]]
                        quads.append(fitz.Quad(*points))
                    mark = page.add_highlight_annot(quads)
                else:
                    index = note_offsets.get(page.number, 0)
                    x = 0.025 + 0.035 * (index // 18) % 0.3
                    y = 0.025 + 0.05 * (index % 18)
                    mark = page.add_text_annot(_display_point(page, x, y), content)
                    note_offsets[page.number] = index + 1
                mark.set_info(content=content, title="审稿工作台", subject=annotation.get("category") or "审稿批注")
                mark.set_colors(stroke=colors.get(annotation.get("severity"), colors["note"]))
                mark.update(opacity=0.4 if rectangles else 1)
            return document.tobytes(garbage=3, deflate=True)
