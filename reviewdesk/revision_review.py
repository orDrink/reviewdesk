"""Build bounded, page-linked comparison evidence from two versions."""

from difflib import SequenceMatcher
import re
import unicodedata


MAX_CHANGES = 24
MAX_SIDE_CHARS = 850


def _units(pages):
    sections = []
    for page in pages:
        for block in re.split(r"\n\s*\n", page["text"]):
            passage = " ".join(block.split())
            if passage:
                sentences = re.split(r"(?<=[.!?。！？])\s+(?=[A-Z0-9\u3400-\u9fff])", passage)
                sections.extend({"page": page["page"], "text": sentence} for sentence in sentences)
    return sections


def _normalize(text):
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"(?<=\w)-\s+(?=\w)", "", text).casefold()


def _excerpt(units):
    parts, remaining = [], MAX_SIDE_CHARS
    for unit in units:
        text = unit["text"]
        if not remaining:
            break
        parts.append({"page": unit["page"], "text": text[:remaining]})
        remaining -= min(remaining, len(text))
    return parts, sum(len(unit["text"]) for unit in units) > MAX_SIDE_CHARS


def compare_versions(previous_pages, current_pages):
    """Find text changes in reading order; sample only when comparison input exceeds its budget."""
    previous = _units(previous_pages)
    current = _units(current_pages)
    if not previous or not current:
        return {"status": "unreadable", "changes": [], "change_count": None, "limited": True}
    matcher = SequenceMatcher(None, [_normalize(unit["text"]) for unit in previous],
                              [_normalize(unit["text"]) for unit in current])
    changes = [(kind, a, b, c, d) for kind, a, b, c, d in matcher.get_opcodes() if kind != "equal"]
    count = len(changes)
    limited = count > MAX_CHANGES
    if limited:
        changes = [changes[index * (count - 1) // (MAX_CHANGES - 1)] for index in range(MAX_CHANGES)]
    evidence = []
    for kind, a, b, c, d in changes:
        before, clipped_before = _excerpt(previous[a:b])
        after, clipped_after = _excerpt(current[c:d])
        limited = limited or clipped_before or clipped_after
        evidence.append({"change": kind, "previous": before, "current": after})
    return {"status": "changed" if evidence else "same_text", "changes": evidence,
            "change_count": count, "limited": limited}
