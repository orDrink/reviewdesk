"""Classify manuscript uploads and identify earlier versions by exact evidence."""

import re
import unicodedata
from pathlib import PurePosixPath


ROLES = {"main", "supplement", "attachment"}
VERSION = re.compile(r"(?:^|(?<=[\d._ (–—-]))r(\d{1,2})\)?$", re.I)
COPY = re.compile(r"\s*\(\d{1,3}\)$")
SUPPLEMENT = re.compile(
    r"(?:^|[\W_])(?:supp(?:l(?:ement(?:ary)?)?)?\d*|supporting[ _.-]+(?:information|material(?:s)?)|"
    r"rebuttal|response[ _.-]+to[ _.-]+(?:the[ _.-]+)?(?:reviewers?|review)|"
    r"reply[ _.-]+to[ _.-]+reviewers?|cover[ _.-]+letter|highlights|graphical[ _.-]+abstract)"
    r"(?=$|[\W_])|补充|附件|逐点回复|回复审稿|审稿回复|审稿意见答复|修订说明",
    re.I,
)
GENERIC_STEMS = {
    "manuscript", "revised-manuscript", "main-manuscript", "main-text", "main", "article", "paper",
    "submission", "document", "download", "original", "revision", "revised", "clean", "tracked",
    "clean-version", "manuscript-clean", "full-text", "稿件", "主稿", "论文", "原稿", "修回稿", "修订稿", "全文",
}


def _normalized(value):
    return unicodedata.normalize("NFKC", value or "").strip().casefold()


def _key(value):
    return re.sub(r"[\W_]+", "-", _normalized(value)).strip("-")


def _versioned(value):
    value = COPY.sub("", _normalized(value))
    matched = VERSION.search(value)
    if matched:
        return int(matched[1]), _key(value[:matched.start()])
    return 0, _key(value)


def reference_key(number):
    return _versioned(number)[1]


def describe(name, kind, role="auto"):
    stem = PurePosixPath(name).stem
    if role == "auto":
        if kind in {"pdf", "document", "supplement"} and SUPPLEMENT.search(_normalized(stem)):
            role = "supplement"
        elif kind == "pdf" or (kind == "document" and PurePosixPath(name).suffix.lower() == ".docx"):
            role = "main"
        else:
            role = "attachment"
    if role == "main" and kind not in {"pdf", "document"}:
        raise ValueError("主稿须为可识别的 PDF 或文档。")
    return role, _versioned(stem)[0] if role == "main" else None


def family_key(name):
    key = _versioned(PurePosixPath(name).stem)[1]
    return key if len(key) >= 4 and key not in GENERIC_STEMS else ""


def apply_roles(items, choices):
    if choices.keys() - {item.key for item in items}:
        raise ValueError("文件用途与当前选择不一致，请重新预览。")
    for item in items:
        item.role, item.revision = describe(item.name, item.kind, choices.get(item.key, "auto"))


def import_identity(items, manual=None, suggested=None):
    primary = [item for item in items if item.role == "main"]
    stems = {key for item in primary if (key := family_key(item.name))}
    sources = (manual or {}, suggested or {}, *(item.metadata for item in items if item.kind == "invitation"),
               *(item.metadata for item in primary))
    references = {
        key for fields in sources if (key := reference_key(fields.get("manuscript_number", "")))
    }
    return {
        "revised": any(item.revision and item.page_count for item in primary),
        "main_hashes": {item.sha256 for item in primary if item.body},
        "notice_hashes": {item.sha256 for item in items if item.kind == "invitation" and item.body},
        "has_items": bool(items),
        "stems": stems,
        "reference": next(iter(references)) if len(references) == 1 else "",
        "journal": next((key for fields in sources if (key := _key(fields.get("journal", "")))), ""),
        "conflict": len(references) > 1 or len(stems) > 1,
    }


def match_reason(identity, record, stored):
    """Offer a record for explicit confirmation. Attachments alone never identify a paper."""
    if identity["conflict"] or not identity["has_items"]:
        return ""
    current = reference_key(record["manuscript_number"])
    if conflicting_reference(identity, record):
        return ""
    journal = _key(record["journal"])
    if journal and identity["journal"] and journal != identity["journal"]:
        return ""
    if any(file["role"] == "main" and file["sha256"] in identity["main_hashes"] for file in stored):
        return "same_main"
    if any(file["kind"] == "invitation" and file["sha256"] in identity["notice_hashes"] for file in stored):
        return "same_notice"
    if current and current == identity["reference"]:
        return "same_reference"
    if not identity["revised"]:
        return ""
    if current and current in identity["stems"]:
        return "revision"
    stems = {family_key(file["name"]) for file in stored if file["role"] == "main"}
    return "revision" if stems & identity["stems"] else ""


def conflicting_reference(identity, record):
    number = reference_key(record["manuscript_number"])
    return bool(number and identity["reference"] and number != identity["reference"])


def predecessors(upload, record, stored, identity, *, allow_choice=False):
    """Return verified automatic and manually selectable earlier main files."""
    if not upload["revision"] or not upload["page_count"] or identity["conflict"]:
        return [], []
    number = reference_key(record["manuscript_number"])
    if conflicting_reference(identity, record):
        return [], []
    stem = family_key(upload["name"])
    exact_reference = bool(number and number in {identity["reference"], stem})
    earlier = sorted(
        (file for file in stored if file["role"] == "main" and file["page_count"] > 0
         and file["revision"] is not None and file["revision"] < upload["revision"]),
        key=lambda file: file["revision"],
        reverse=True,
    )
    verified = [file for file in earlier if exact_reference or (stem and stem == family_key(file["name"]))]
    return verified, earlier if allow_choice else verified


def suggested_previous(verified):
    if not verified or (len(verified) > 1 and verified[0]["revision"] == verified[1]["revision"]):
        return None
    return verified[0]
