"""Physical-page selection for submission bundles and bounded cross-page evidence lookup."""
from collections import Counter
import re
import unicodedata

# Narrow evidence reranking to numeric values and compound labels.

_QUANTITY = re.compile(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s*%)?(?![\w.]\d)")
_ABBR = re.compile(r"\b[A-Z]{2,8}\b")
_EXPLICIT = re.compile(r"(?i)\b(?:table|fig(?:ure)?\.?|eq(?:uation)?\.?)\s*[A-Z]?\d+\b|[图表]\s*\d+")


def _anchors(text):
    text = unicodedata.normalize('NFKC', text)
    numbers = {m[0].replace(',', '').replace(' ', '') for m in _QUANTITY.finditer(text)}
    numbers = {n for n in numbers if '.' in n or '%' in n or len(n) >= 3}
    labels = {re.sub(r'[.\s]+', '', m[0].lower()) for m in _EXPLICIT.finditer(text)}
    return numbers, labels, set(_ABBR.findall(text))


def _extra(query, passage):
    nums, labels, acronyms = query
    values, refs, codes = passage
    overlap = nums & values
    # Several independent coincident anchors deserve priority.
    specific = sum(2 if '%' in n or '.' in n else 1 for n in overlap)
    table = bool(labels & refs)
    score = 1.5 * specific + 3.0 * table + 1.2 * max(0, len(acronyms & codes)-1)
    strong = (specific >= 2 or table or bool(overlap and acronyms & codes))
    return score, strong


def _duplicate(marked, clean):
    # Compare runs of four words. A section label alone is insufficient to skip text.
    def phrases(parts):
        words = re.findall(r"[^\W\d_]{3,}", " ".join(parts).casefold())
        return set(zip(words, words[1:], words[2:], words[3:]))

    a, b = phrases(marked), phrases(clean)
    common = len(a & b)
    return common >= 30 and common >= .5 * min(len(a), len(b)) and common >= .25 * max(len(a), len(b))


def prepare(source, coverage, images=()):
    """Keep the original page IDs. Never change the text used for translation or viewing."""
    sections = {i["page"]: i["role"] for i in coverage.get("document_sections", [])}
    roles, current = {}, "main"
    for number in source:
        role = sections.get(number)
        if role and role not in {"front", "cover"}:
            current = role
        roles[number] = role or current
    grouped = {role: [n for n in source if roles[n] == role] for role in set(roles.values())}
    skip = set(coverage.get("attachment_link_pages", ()))
    figure_only = set(coverage.get("figure_only_pages", ())) - set(images)
    skip.update(figure_only)
    if figure_only:
        coverage["unseen_figure_pages"] = sorted(figure_only)
    # A stand-alone response or cover file can itself be the user's chosen document.
    main = {n for n, role in roles.items() if role in {"main", "marked", "clean"} and n not in skip and source[n]}
    replies = {}
    if main:
        for role in ("cover", "front"):
            skip.update(grouped.get(role, ()))
        if grouped.get("response"):
            replies = {n: source[n] for n in grouped["response"] if source[n]}
            skip.update(replies)
            coverage["response_pages"] = list(replies)
        marked, clean = grouped.get("marked", []), grouped.get("clean", [])
        if marked and clean and list(sections.values()).count("marked") == list(sections.values()).count("clean") == 1:
            if _duplicate((source[n] for n in marked), (source[n] for n in clean)):
                skip.update(marked)
                coverage["duplicate_marked_pages"] = marked
    if grouped.get("supplement"):
        coverage["embedded_supplement_pages"] = [n for n in grouped["supplement"] if n not in skip]
    primary = {n: text for n, text in source.items() if text and n not in skip}
    if skip:
        coverage["excluded_review_pages"] = sorted(skip)
    coverage["review_text_bytes"] = sum(len(text.encode()) for text in primary.values())
    return primary, roles, replies


def with_roles(parts, roles):
    return [{**part, "role": roles[part["page"]]} if roles.get(part["page"], "main") != "main" else part
            for part in parts]


# Synonyms for common "not reported" claims. Hits are leads to check, never verdicts.
_TOPICS = [re.compile(pattern, re.I) for pattern in (
    r"\b(?:cross[- ]?validation|k[- ]?fold|(?:\w+[- ])fold cv|cv)\b|交叉验证",
    r"\b(?:mae|rmse|mse|mape|mean absolute error|mean square(?:d)? error|error metrics?)\b|误差指标",
    r"\b(?:hardware|cpu|gpu|processor|intel|ram|workstation|nvidia)\b|硬件|处理器",
    r"\b(?:training set|test set|data split|training data|train[- /]test|held[- ]out|hold[- ]out)\b|划分|训练集|测试集",
    r"\b(?:hyperparameters?|grid search|random search|bayesian optimi[sz]ation)\b|超参数",
    r"\b(?:noise|noisy|snr)\b|噪声",
    r"\b(?:false[- ]alarms?|false[- ]positives?|specificity|false positive rate)\b|误报",
    r"\b(?:confidence intervals?|uncertaint\w*|bootstrap|standard deviation|variance|error bars?)\b|不确定|置信区间|标准差",
    r"\b(?:sample size|replicates?|replicat\w+|repetitions?|specimens?)\b|样本量|重复次数",
    r"\b(?:baseline|benchmark|ablation)\b|基准|消融",
)]
_ABSENCE = re.compile(r"\b(?:no|not|missing|unclear|unreported|without|omit\w*|lack\w*|absent|never|unspecified|"
                      r"doesn['’]t|fails? to|only|insufficient)\b|未|缺乏|没有|仅|不足", re.I)
_IGNORE = set("about after using study their there these where which should model without reported report "
              "missing details unspecified cannot training results could manuscript table data from only this".split())


def _passages(source):
    for number, text in source.items():
        text = " ".join(text.split())
        for start in range(0, len(text), 440):
            part = text[start:start + 580]
            yield number, part, {i for i, pattern in enumerate(_TOPICS) if pattern.search(part)}, _keywords(part)
            if start + 580 >= len(text):
                break


def _keywords(text):
    terms = set(re.findall(r"[a-z][a-z0-9-]{3,}", text.lower())) - _IGNORE
    for word in re.findall(r"[\u3400-\u9fff]{3,}", text):
        terms.update(word[i:i+3] for i in range(len(word)-2))
    return terms


def cross_checks(evidence, source, replies, *, roles=None, budget=20000):
    """Retrieve exact, labelled passages, including later pages omitted by summary compression."""
    if not evidence or not budget:
        return []
    roles = roles or {}
    passages = list(_passages(source)) + list(_passages(replies))
    freq = Counter(term for _, _, _, words in passages for term in words)
    anchors = {}
    groups = []
    for item in sorted(evidence, key=lambda x: not _ABSENCE.search(x["comment"])):
        comment = item["comment"]
        topics = {i for i, pattern in enumerate(_TOPICS) if pattern.search(comment)}
        words = _keywords(comment)
        matches = []
        selected = []
        query = _anchors(comment)
        use_anchors = query[0] or query[1] or len(query[2]) >= 2
        for n, text, found, tokens in passages:
            hits = topics & found
            shared = words & tokens
            bonus, strong = 0, False
            if use_anchors:
                if text not in anchors:
                    anchors[text] = _anchors(text)
                bonus, strong = _extra(query, anchors[text])
            if not hits and len(shared) < 2 and not (strong and (shared or query[2] & anchors[text][2])):
                continue
            # Favor passages that actually name the measurements over generic discussion.
            score = 3 * len(hits) + sum(1 / freq[word] ** .5 for word in sorted(shared))
            score += min(2, .45 * sum(len(set(m.group().lower() for m in _TOPICS[i].finditer(text))) for i in hits))
            if hits and re.search(r"\d(?:\.\d+|%|\s+(?:runs|seeds|GB|samples|tests))", text, re.I):
                score += .4
            if hits and roles.get(n) in {"clean", "main", "marked"}:
                score += .75
            matches.append((score + bonus, n, text, hits))
        used_pages, matched = set(), set()
        response_seen = False
        for score, n, text, hits in sorted(matches, key=lambda m: (m[1] in replies, -m[0])):
            response = n in replies
            if (n in used_pages or
                    (response and response_seen) or (used_pages and topics and not response and not (hits - matched))):
                continue
            selected.append({"index": item["index"], "page": n, "text": text,
                             "role": "reviewer_response" if response else roles.get(n, "main")})
            used_pages.add(n)
            response_seen |= response
            matched.update(hits)
            if len(used_pages) >= 3:
                break
        groups.append(selected)
    # Share a passage across findings without losing the later index. Allocate one
    # lead per issue before spending remaining context on second and third leads.
    checks, seen = [], {}
    for rank in range(3):
        for group in groups:
            if len(group) <= rank:
                continue
            entry = group[rank]
            key = (entry["page"], entry["text"])
            if key in seen:
                seen[key].setdefault("also_for", []).append(entry["index"])
                continue
            cost = len(entry["text"].encode()) + 110
            if cost <= budget:
                budget -= cost
                checks.append(entry)
                seen[key] = entry
    return checks

