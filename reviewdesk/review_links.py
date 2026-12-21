"""Link claims to exact passages and numbered objects in the current manuscript only."""
import re
import unicodedata
from collections import defaultdict, Counter

METHOD = (
    "You are the referee responsible for the validity of the research design. Assume the authors "
    "can supply every missing parameter and an exact reproduction tomorrow. Which conclusions "
    "would STILL be uncertain? Work from the actual decision each method embodies. Would another "
    "credible route to measuring the same quantity, selecting the sample, choosing the reference, "
    "or generating the comparison yield a different answer? Why? Distinguish justification of a "
    "choice from disclosure of its settings. Focus on the former. Trace each inference beyond the "
    "main contribution to its stated boundary conditions and practical feasibility. Where relevant "
    "test the assumption at the beginning, during and after the described operation. Identify the "
    "specific observation that would distinguish two explanations. If the authors already supply "
    "it, use it and discard the criticism. Avoid lists of missing protocol details in this pass. "
    "Start from the paper's final claims and work backwards. Return an additional array method_checks "
    "(one to three independent conclusions). Each item: claim_zh (exact scope of inference), method_zh "
    "(specific design choice or proxy and what it actually measures), limit_zh (strongest defensible "
    "conclusion and what could reverse it), each <=75 Chinese characters, claim_page, claim_quote, "
    "method_page, method_quote (integer physical pages, each quote 7-15 contiguous original words). "
    "Find the specific operation connecting inputs to outcomes: selection, transformation, estimation, "
    "intervention, or assumed mechanism. Ask why that operation is valid for the stated target. "
    "Identify which information it discards or confounds. Trace how that affects the actual metric, "
    "ranking or generalization. For each decisive design choice compare with the simplest credible "
    "alternative under identical constraints. Check whether the advantage follows by construction, "
    "whether an intermediate assumption is independently tested, and what remains true if it fails. "
    "For qualitative and review papers use the chain from inclusion and classification to synthesis. "
    "Test author-favorable explanations against methods and observed results before objecting. "
    "Translate consequential unresolved steps into concrete issues even if the headline result survives. "
    "Prefer the exact step and discriminating comparison over generic calls for more validation. "
    "Never manufacture a flaw to complete a chain. Do not put doubts in the claim or method fields. "
)
PAIR = (
    " For a finding comparing two passages also provide support_page and support_quote (a second, "
    "distinct, continuous 7-16 word original span, possibly on another supplied page). "
    "Anchor the actual operation in the primary quote and its claimed consequence or comparison "
    "in the other. Include the exact figure, table or equation number in the comment when "
    "the finding relies on that object. A caption alone cannot verify a plotted value."
)
CHECK = (
    " linked_sources are retrieval aids. Compare the actual method to its stated purpose and conclusion. "
    "Distinguish a caption or a printed formula number from evidence of a value. Verify that cited "
    "objects, symbols, populations and conditions agree. If a specific transformation can change the "
    "result, keep a precise question about that step even if the direction is unknown. State the "
    "surviving boundary of the claim. Withhold claims that require unreadable notation or unseen pixels. "
    "For signed quantities, test BOTH directional and signed conventions before claiming a sign error. "
    "If a conventional definition would resolve it and the definition is unclear, ask only for the "
    "definition. Do not claim that an implementation is wrong."
)
OCR = re.compile(r"\[(?:page ocr,|formula ocr )", re.I)
MARK = re.compile(r"(?P<kind>fig(?:ure)?s?\.?|tables?|eq(?:uation)?s?\.?|图|表|公式|式)\s*"
                  r"[(（]?\s*(?P<num>[a-z]?\d{1,3}(?:\.\d+)?)(?!\d)", re.I)
EQ = re.compile(r"[(（]([a-z]?\d{1,3}(?:\.\d+)?[a-z]?)[)）]\s*[,.;]?\s*$", re.I)
MATH = re.compile(r"[=∑∫∂≤≥≈∝±×∏√→∈∇α-ω_^]| {2,}[+\-−/] {2,}")
LABEL = {"figure": "图", "equation": "式", "table": "表"}


def _symbolic(text):
    # Retain signs, digit order, decimals and units. Subscripts stay distinct from exponents.
    text = text.replace("−", "-").replace("‑", "-").replace("‐", "-")
    return re.sub(r"([_^])\{([a-z0-9+-]{1,8})\}", r"\1\2", text)


def _usable(text):
    return 24 <= len(text) <= 550 and sum(c.isalpha() for c in text) >= 14


def margins(block, normalize):
    """Only allow a repeated running header, and monotone line numbers confirmed by neighbors."""
    headers = defaultdict(list)
    numbers = defaultdict(list)
    for part in block:
        text, n = part["text"], part["page"]
        head = text.split("\n\n", 1)
        if len(head) == 2 and 24 < len(head[0]) < 210 and re.match(r"https?://doi\.org/", head[0]):
            headers[normalize(head[0])].append(n)
        numbers[n].extend(int(m[1]) for m in re.finditer(r"(?m)^(\d{1,4}) {2,}(?=\S)", text))
    return ({n: h for h, ns in headers.items() if len(set(ns)) > 1 for n in ns},
            {n: {k for k in nums if k >= 10 and k % 5 == 0 and k-5 in nums and k+5 in nums}
             for n, nums in numbers.items()})


def recover(quote, page, pages, chunks, layout=None):
    """Return original source text only. Never turn approximate similarity into verification."""
    if not _usable(quote) or page not in chunks:
        return None
    original = pages[page]
    folded = _symbolic(quote)
    if not OCR.search(original) and _symbolic(original).count(folded) == 1:
        # Recover the exact span with braces as printed by the extractor.
        pattern = re.escape(folded).replace(r"\-", r"[-−‐‑]")
        pattern = re.sub(r"([_^])([a-z0-9]{1,8})", r"\1(?:{\2}|\2)", pattern)
        m = re.search(pattern, original)
        if m and _symbolic(m[0]) == folded and any(m[0] in t for t in chunks[page]):
            return m[0], "typography", []
    headers, numbers = layout or ({}, {})
    for number in numbers.get(page, ()) if not OCR.search(original) else ():
        for match in re.finditer(r" " + str(number) + " ", original):
            for split in re.finditer(r"(?<=\w) (?=[a-z])", quote):
                left, right = quote[:split.start()], quote[split.end():]
                if min(len(left), len(right)) < 8:
                    continue
                span = left + match[0] + right
                if original.count(span) == 1 and any(span in t for t in chunks[page]):
                    return span, "margin", []
    # Match a continuous phrase crossing an actual physical boundary. Never bridge sampled gaps.
    for left in (page, page - 1):
        right = left + 1
        if left not in chunks or right not in chunks:
            continue
        a, b = pages[left], pages[right]
        if OCR.search(a) or OCR.search(b):
            continue
        # Only remove an isolated physical page number and a repeated publisher masthead.
        if headers.get(right) and b.startswith(headers[right] + " "):
            b = b[len(headers[right])+1:]
            a = a.removesuffix(" " + str(left))
        for split in re.finditer(" ", quote):
            first, second = quote[:split.start()], quote[split.end():]
            if not (_usable(first) and len(second) >= 8 and second[:1].isalpha()):
                continue
            if not (a.endswith(first) and b.startswith(second)):
                continue
            if not _usable(second):
                second = b[:95].rsplit(" ", 1)[0]
            if not (_usable(second) and pages[left].count(first) == pages[right].count(second) == 1):
                continue
            if not (any(first in t for t in chunks[left]) and any(second in t for t in chunks[right])):
                continue
            return first, "boundary", [dict(page=right, quote=second, kind="continuation")]
    return None


def exact(row, prefix, chunks, pages, normalize):
    n, text = row.get(prefix + "_page"), row.get(prefix + "_quote")
    if type(n) is not int or n not in chunks or not isinstance(text, str) or len(text) > 300:
        return None
    key = normalize(text)
    if (not _usable(key) or not any(key in s for s in chunks[n])
            or pages[n].count(key) != 1 or OCR.search(pages[n].split(key)[0] + key)):
        return None
    return {"page": n, "quote": text.strip(), "kind": prefix}


def checks(reply, block, pages, normalize):
    rows = reply.get("method_checks")
    if not isinstance(rows, list):
        return []
    chunks = defaultdict(list)
    for part in block:
        chunks[part["page"]].append(normalize(part["text"]))
    result = []
    for row in rows[:3]:
        fields = ("claim_zh", "method_zh", "limit_zh")
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip() for k in fields):
            continue
        anchors = [exact(row, role, chunks, pages, normalize) for role in ("claim", "method")]
        clean = [a for a in anchors if a]
        if len(clean) == 2 and normalize(clean[0]["quote"]) == normalize(clean[1]["quote"]):
            clean.pop()
        if clean:
            result.append({**{k: row[k].strip()[:180] for k in fields}, "anchors": clean})
    return result


def _key(m):
    prefix = m['kind'].lower()
    kind = "figure" if prefix.startswith(("fig", "图")) else "table" if prefix.startswith(("tab", "表")) else "equation"
    return kind, m['num'].lower()


def index_objects(source, *, display=False):
    """Keep ambiguous references out, including inline mentions and bibliography numbers."""
    found = defaultdict(list)
    for n, page in source.items():
        lines = OCR.split(page)[0].splitlines()
        for j, raw in enumerate(lines):
            line = unicodedata.normalize("NFKC", raw).strip()
            if not line:
                continue
            m = MARK.match(line)
            eq = EQ.search(line)
            if m and _key(m)[0] != "equation":
                key = _key(m)
                tail = line[m.end():]
                if tail and not ((display and re.match(r"^\s+[|｜]\s*\S", tail))
                                 or re.match(r'''^(?:[.:：|]|\s+[-"“–—A-Z\u4e00-\u9fff])''', tail)
                                 and not re.match(r"^\.\s+(?:These|This|It|In |We |The results)", tail)):
                    continue
                snippet = raw.strip()
                if len(snippet) < 16 and j+1 < len(lines):
                    snippet += " " + lines[j+1].strip()
            elif eq and (MATH.search(line[:eq.start()]) or (display and eq.start() <= 48 and
                         len(line.split("  ")) >= 2 and MATH.search(" ".join(lines[max(0,j-2):j+2]))) or
                         (eq.start() < 12 and MATH.search(" ".join(lines[max(0,j-2):j+1])))):
                key = "equation", eq[1].lower()
                snippet = " ".join(lines[max(0,j-1):j+1]).strip()[-230:] if eq.start() < 16 else raw.strip()
            else:
                continue
            if len(snippet) < 5:
                continue
            found[key].append(dict(page=n, kind=key[0], label=LABEL[key[0]]+" "+key[1].upper(),
                                   quote=snippet[:240]))
    return {k: v[0] for k, v in found.items() if len(v) == 1}


def attach(source, issues, coverage, *, display=False):
    # Fragmented math and nonstandard captions are navigation aids only. Index
    # these after model review so a tentative reading never supports a verdict.
    objects = index_objects(source, display=display)
    for issue in issues:
        if not issue.get("verified"):
            continue
        refs = issue.setdefault("linked_sources", [])
        text = " ".join(issue.get(k, "") for k in ("comment_en", "comment_zh", "quote"))
        text += " " + " ".join(r["quote"] for r in refs if r["kind"] in ("support","continuation"))
        # A numbered reference in the very same sentence may not be copied into the quote.
        quote = issue["quote"]
        page = source[issue["page"]]
        pos = page.casefold().find(quote.casefold())
        if pos >= 0:
            context = page[max(0, pos-110):pos+len(quote)+110]
            text += " " + next((s for s in re.split(r"[\n。!?]|(?<!Fig)(?<!Eq)\.\s+", context)
                                 if quote.casefold() in s.casefold()), "")
        for key in dict.fromkeys(_key(m) for m in MARK.finditer(text)):
            if key in objects and len(refs) < 5 and not any(r.get("label") == objects[key]["label"] for r in refs):
                ref = objects[key].copy()
                if display:
                    ref["navigation_only"] = True
                refs.append(ref)
        if not refs:
            issue.pop("linked_sources")
    coverage["object_index"] = dict(Counter(k for k, _ in objects))
    coverage["linked_issues"] = sum(bool(i.get("linked_sources")) for i in issues)
    coverage["cross_page_issues"] = sum(any(r["page"] != i["page"] for r in i.get("linked_sources", [])) for i in issues)
    coverage["anchor_repairs"] = dict(Counter(i["anchor_repair"] for i in issues if i.get("anchor_repair")))

