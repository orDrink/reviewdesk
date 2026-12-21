"""Offline scoring for blinded public benchmarks only. Never used to generate reviews."""
import re
import unicodedata


def canonical(s):
    if not isinstance(s, str):
        return ""
    value = unicodedata.normalize("NFKC", s).casefold().replace("\u00ad", "")
    # Repair spacing around PDF word breaks, without dropping signs, decimal points or digits.
    value = re.sub(r"(?<=[a-z])\s*[-‐‑]\s*(?=[a-z])", "-", value)
    return " ".join(value.split())


def grounded(quote, text, minimum=18):
    q = canonical(quote)
    return len(q) >= minimum and q in canonical(text)


def quality(row, pages):
    """Do not grant full scientific credit without an exact passage on the proposed page."""
    c, i = row["C"], row["I"]
    if any(type(n) is not int or n not in (0, 1, 2) for n in (c, i)):
        raise ValueError("Invalid grade")
    p = row.get("p")
    evidence = type(p) is int and grounded(row.get("evidence"), pages.get(p), 24)
    return dict(correctness=c if evidence else min(c, 1), importance=i, anchored=evidence)


def matches(a, b, opinions):
    """Two orders. Keep strict same-comment agreement and isolate genuine disagreements."""
    result = {}
    for key in opinions:
        def vote(row):
            return next((label for label in ("D", "P") if key in row.get(label, ())), "-")
        left, right = vote(a), vote(b)
        if left == right == "-":
            continue
        result[key] = dict(strict=left if left == right else ("-" if "-" in (left, right) else "P"),
                           disputed=left != right, votes=[left, right])
    return result


def resolve(pair, opinion, adjudication):
    """Keep both metrics. No upgrade from mere lexical overlap or pooled fragments."""
    if not pair["disputed"] or not isinstance(adjudication, dict):
        return pair["strict"]
    result = adjudication.get("grade")
    if result not in ("D", "P", "-") or not canonical(adjudication.get("why")):
        return pair["strict"]
    if result == "-":
        return "-"
    if result == "D" and "D" not in pair["votes"]:
        return pair["strict"]
    quote = adjudication.get("span")
    if not any(grounded(quote, opinion.get(lang), 12) for lang in ("en", "zh")):
        return pair["strict"]
    if result == "D" and (adjudication.get("same_condition") is not True
                          or adjudication.get("same_challenge") is not True):
        return "P"
    return result

