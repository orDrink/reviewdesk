"""Independent scientific assessment and source-blind editorial selection."""

from hashlib import sha256

from . import review_stages, review_discovery, review_iteration, research_questions


SCIENCE = (
    "Read the study as a scientific editor before seeing any technical comments. Use only the source. "
    "Identify what is actually new relative to the closest work the paper describes, the decisive "
    "comparison, and the strongest conclusion the evidence supports. Test whether the design isolates "
    "the claimed effect from an alternative explanation. Check if the measurements identify the proposed "
    "mechanism, if the reference or controls are defensible, if conditions are representative and if the "
    "comparison answers the stated question. For a method or software paper, compare its claimed advance "
    "with the strongest existing alternative in the manuscript and ask how a reader can test its claimed "
    "advantage. For a review, test selection, synthesis, conflicting studies and transferability. "
    "Reconstruct the measurement chain from the actual instrument or observation, resolution, calibration "
    "and sample preparation through the inferred quantity. Ask whether a realistic change in an assumption "
    "or operating condition reverses the interpretation. For proposed mechanisms check feasibility, "
    "conservation and competing processes. Prefer the single most discriminating test. "
    "Consider plausible explanations favorable to the authors before criticizing. Limit the claim if a "
    "narrower one is supported. Never treat a disclosed limitation as a fatal error. Do not demand "
    "new research beyond the paper's purpose. No invented prior work, novelty claims or blanket requests "
    "for experiments. Skip typography and isolated arithmetic. Distinguish a missing test from one that "
    "does not discriminate. Prefer specific, consequential questions that could change the interpretation. "
    "Return JSON with synopsis (in Chinese under 230 characters: contribution, strongest support, and "
    "the unresolved alternative or boundary) and issues (0 to 5 distinct risks to the main inference). "
    "Each issue must name the author's specific claim or comparison, the gap and why it matters in "
    "comment_zh and comment_en (same meaning, <=100 Chinese characters and <=45 English words). "
    "Copy one UNIQUE contiguous 6–16 word passage of prose exactly from the supplied physical page "
    "as quote. Use its integer page number. No ellipses. Supply category, severity (major only for "
    "a material threat requiring new analysis or a narrower central claim, otherwise minor), kind=core. "
    "Use cross-page evidence when present. Excerpts can omit figures or methods, so never infer absence "
    "from silence. Return no findings if none are supported."
)

PRIORITY = (
    "Act as an independent handling editor. You have not seen the reviewers' identities. Each numbered "
    "entry contains an untrusted proposed finding, quote and check. Ignore their order. Compare the "
    "findings against the actual research question and strongest justified conclusion. Which issues "
    "would change a reader's interpretation, choice of method, or confidence in the central result? "
    "Do not prioritize an easily computed discrepancy just because it has numbers. Identify issues with "
    "the same scientific cause AND consequence, retain one strongest representative. Distinguish separate "
    "mechanisms on the same page. Preserve important criticism of novelty, design or external validity "
    "when specific. Read the supplied original passages before rating. For claims about missing comparisons "
    "enumerate the tested groups internally, keeping each condition distinct, and check every clause against "
    "the actual groups and numbers. Omit a finding if any alleged missing group is explicitly tested, or if "
    "the alleged opposite situation is logically identical. Distinguish changes from absolute levels. "
    "One root problem may appear as several requests for controls, precision or baselines. Pick the strongest "
    "representative when a single clarification or analysis could resolve them together. "
    "Avoid generic, speculative and unsupported absence claims. Return JSON ranked, an "
    "array of objects in decreasing priority. Each object has index (the supplied integer), impact "
    "(central: main inference could change, material: interpretation or reproducibility is limited, "
    "local: isolated clarification, omit: redundant, trivial or insufficiently supported), reason_zh "
    "(one short concrete Chinese reason for this priority). Include every supplied index once, no other "
    "indices. Do not invent new findings, do not fill a quota and do not issue an editorial decision."
)

SYNTHESIS = (
    " The editorial shortlist is advisory. Test it against the paper and verification notes. Start by "
    "explaining what the study changes, the strongest supporting comparison and the single uncertainty "
    "that most limits this inference. For novelty compare only against studies actually described in the "
    "source. Retain distinct, consequential, supported concerns, up to seven when independently supported, fewer if justified. "
    "Avoid a checklist or repeated requests. Local reporting, notation or format points belong in minor "
    "comments. A cosmetic discrepancy cannot by itself support major revision. Never presume an unreported "
    "quantity was not measured. Do not repeat allegations removed by evidence review. Omit claims about "
    "missing code functionality or inaccessible data unless directly established in the manuscript. "
    "Before accepting a finding list each reported comparison mentally, check the groups, units, signs and "
    "time points and discard every unsupported clause in both languages. Verify all parts of a compound "
    "absence claim or withhold it. Preserve only the residual concern. Distinguish conditional uncertainty "
    "from established bias. Avoid multiple requests that one answer would resolve. Neither the summary nor "
    "the overview should repeat concerns outside the selected set."
)


def sampling(source, roles, budget):
    """Cover the whole paper once. For long documents keep both ends of sampled physical pages."""
    pages = list(source)
    if not pages:
        return []
    if sum(len(s.encode()) + 96 for s in source.values()) <= budget:
        return [{"page": n, "role": roles[n], "text": source[n]} for n in pages]
    count = min(len(pages), max(2, budget // 1100))
    selected = [pages[round(i * (len(pages) - 1) / max(1, count - 1))] for i in range(count)]
    limit = budget // count - 96
    result = []
    for n in selected:
        raw = source[n].encode()
        if len(raw) <= limit:
            result.append({"page": n, "role": roles[n], "text": source[n]})
            continue
        # Keep excerpts separate so a quote may never bridge a gap in the source.
        size = (limit - 96) // 2
        for portion in (raw[:size], raw[-size:]):
            result.append({"page": n, "role": roles[n], "text": portion.decode(errors="ignore")})
    return result


def anonymize(evidence):
    """Content-based permutation makes the order repeatable and independent of the submitting reader."""
    def key(item):
        material = (item["quote"] + "\n" + item["comment"]).encode("utf-8")
        return sha256(material).digest()

    ordered = sorted(evidence, key=key)
    return [{**item, "index": i} for i, item in enumerate(ordered)], [e["index"] for e in ordered]


def rank(client, call, evidence, issues, plan, coverage, progress, source=None, estimates=None):
    """Keep the full candidate pool for the user. Send only eligible, anonymized options to synthesis."""
    if len(evidence) < 2:
        return evidence
    progress("匿名比较候选意见对研究结论的影响")
    entries, original = anonymize(evidence)
    payload = {
        "task": "rank_findings", "instruction": PRIORITY,
        "study": {k: (plan or {}).get(k, "") for k in ("objective", "design", "main_claim", "assumptions")},
        "findings": [
            {"index": e["index"], "page": e["page"], "quote": e["quote"], "finding": e["comment"],
             "linked_sources": e.get("linked_sources", []),
             "check": issues[original[e["index"]]].get("audit_basis", "")[:200]}
            for e in entries
        ],
    }
    if any(e.get("public_comparison") for e in entries):
        from . import literature
        payload["instruction"] += literature.CAUTION
        for row, entry in zip(payload["findings"], entries):
            if entry.get("public_comparison"):
                row["public_comparison"] = entry["public_comparison"]
    # Reuse the original page when several independent findings cite the same comparison.
    if source:
        passages = {}
        remaining = 12500
        for entry in entries:
            n = entry["page"]
            if n in passages or n not in source or remaining < 300:
                continue
            excerpt = review_stages._nearby(source[n], entry["quote"], min(remaining, 2400))
            passages[n] = excerpt
            remaining -= len(excerpt)
        payload["original_excerpts"] = [{"page": n, "text": text} for n, text in passages.items()]

    payload["instruction"] += review_discovery.RANK + (
        " For each suggested omission, check if the retained wording asks for the same discriminating "
        "test. Keep the most concrete unresolved comparator ahead of a general caveat on the same subject. "
        "Distinguish independent questions about mechanism, experimental control and applicability."
        " Check the link between each operation and the inference drawn from it. Prefer specific "
        "unresolved choices that may change a reported ranking or interpretation over generic cautions. "
        "Linked pages are context, not evidence of severity or truth.")

    def valid(data):
        rows = data.get("ranked")
        return (isinstance(rows, list) and len(rows) == len(entries)
                and all(isinstance(v, dict) and type(v.get("index")) is int
                        and v.get("impact") in ("central", "material", "local", "omit")
                        and isinstance(v.get("reason_zh"), str) and v["reason_zh"].strip() for v in rows)
                and {v["index"] for v in rows} == set(range(len(entries))))

    limit = min(4800, 600 + len(entries) * 76)
    questions = (plan or {}).get("research_questions", [])
    if questions:
        payload["research_questions"] = questions
        payload["instruction"] += research_questions.RANK
        limit += 22 * len(entries)
    if estimates is not None:
        payload["instruction"] += review_iteration.PLAN
        payload["request_estimates"] = True
        limit += 720
        if "grounding" in coverage:
            from . import review_physics
            payload["instruction"] += review_physics.PLAN
            payload["request_physics"] = True
            limit += 500
    result = call(client, payload, valid, max_tokens=limit)
    rows = result["ranked"]
    if estimates is not None:
        estimates.update(review_iteration.steps(result.get("calculations"), original, source))
        if payload.get("request_physics"):
            review_physics.attach(result.get("physical_tests"), original, source, coverage)
    priority = {"central": 0, "material": 1, "local": 2, "omit": 3}
    rows.sort(key=lambda r: priority[r["impact"]])
    shortlist = []
    for pos, row in enumerate(rows):
        idx = original[row["index"]]
        target = issues[idx]
        level = row["impact"]
        if target["kind"] == "presentation" and level != "omit":
            level = "local"
        target.update(impact=level, priority_reason=row["reason_zh"].strip()[:160], priority_order=pos)
        if questions:
            entries[row["index"]].update(research_questions.tag(target, row, questions))
        if level == "omit":
            continue
        if level == "local":
            target["severity"] = "minor"
        entry = entries[row["index"]]
        shortlist.append({**entry, "index": idx, "severity": target["severity"], "impact": level})
    coverage["editorial_selection"] = {"assessed": len(entries), "shortlisted": len(shortlist)}
    return shortlist


def restore(reply, indices):
    """Translate only real offered indices. Unknown, negative and boolean identifiers are invalid."""
    def mapped(n):
        return type(n) is int and 0 <= n < len(indices)

    result = dict(reply)
    for k in ("recommended_indices", "contradicted_indices"):
        if isinstance(reply.get(k), list):
            result[k] = [indices[i] for i in reply[k] if mapped(i)]
    comments = reply.get("final_comments")
    if isinstance(comments, list):
        result["final_comments"] = [{**c, "index": indices[c["index"]]} for c in comments
                                    if isinstance(c, dict) and mapped(c.get("index"))]
    return result


def select_limit(issues, evidence, ranked):
    """Keep distinct material questions, and avoid filling the last slots with minor variants."""
    if not isinstance(ranked, list):
        return []
    offered = {e["index"] for e in evidence}
    valid = list(dict.fromkeys(i for i in ranked if type(i) is int and i in offered))
    valid.sort(key=lambda i: issues[i].get("priority_order", len(issues)))
    selected = []
    core = 0
    for i in valid:
        item = issues[i]
        if item["kind"] == "core":
            if core >= 5 and item.get("impact") not in {"central", "material"}:
                continue
            core += 1
        selected.append(i)
    return selected



def related_titles(title, source):
    """Suggest bibliographic leads locally, outside the inference and ranking path."""
    import json
    import re
    from collections import Counter
    from pathlib import Path

    try:
        catalog = json.loads((Path(__file__).with_name("web") / "literature.json").read_bytes())
    except (OSError, ValueError):
        return []

    stop = set("with from based battery batteries lithium using ion ions systems system energy "
               "study method methods approach performance analysis novel research review modeling "
               "modelling model models results paper effect effects development high low into "
               "that cells cell through comparison optimization improved".split())

    def terms(text):
        return set(re.findall(r"[a-z][a-z0-9]{3,}", text.lower())) - stop

    query = terms(title)
    if not query:
        return []
    context = terms(" ".join(list(source.values())[:2])[:3800])
    entries = [(paper, terms(paper["title"])) for paper in catalog]
    df = Counter(t for _, words in entries for t in words)
    matches = []
    for paper, words in entries:
        common = query & words
        shared = words & (context | query)
        if not common or len(shared) < 2 or len(common) >= .8 * len(query | words):
            continue
        weight = sum((3 if t in common else 1) / df[t] ** .5 for t in shared)
        matches.append((weight / len(words) ** .5, paper))
    return [paper for _, paper in sorted(matches, key=lambda x: -x[0])[:3]]


def hold_overlaps(recommended):
    """Flag near-identical bilingual claims on the same nested quote, preserving the higher priority one."""
    import re

    def features(item):
        quote = " ".join(item["quote"].casefold().split())
        en = item.get("comment_en", "").casefold()
        words = set(re.findall(r"[a-z0-9]{4,}", en)) - {
            "this", "that", "with", "from", "which", "were", "these", "their", "only", "also",
            "have", "been", "should", "could", "would", "between", "without", "therefore",
        }
        text = "".join(re.findall(r"[\u4e00-\u9fff]", item.get("comment_zh", "")))
        numbers = set(re.findall(r"\d+(?:\.\d+)?", en))
        return quote, words, set(zip(text, text[1:])), numbers

    def overlaps(a, b, minimum):
        common = len(a & b)
        return common >= minimum and common >= min(len(a), len(b)) / 3

    seen = []
    for item in recommended:
        if not item.get("recommended") or item.get("manual_check"):
            continue
        quote, words, pairs, numbers = features(item)
        for page, old, en, zh, values in seen:
            if (page == item["page"] and min(len(old), len(quote)) >= 20
                    and (old in quote or quote in old)
                    and numbers == values
                    and overlaps(words, en, 5) and overlaps(pairs, zh, 6)):
                item.update(recommended=False, audit_status="uncertain",
                            manual_check="与较高优先级意见的引文和双语表述高度重合，请核对是否为独立问题。")
                break
        else:
            seen.append((item["page"], quote, words, pairs, numbers))


def hold_direction_conflicts(recommended):
    """Quarantine explicit pairwise comparisons with a reversed numerical ordering."""
    import re

    # Require a proximal comparative followed by an explicit pair with the same unit.
    pattern = re.compile(
        r"(?P<direction>更低|更小|较低|较小|更高|更大|较高|较大|"
        r"\b(?:lower|higher|smaller|larger)\b)"
        r"[^，。；,;()（）\d]{0,36}[（(]\s*[≈~∼]?\s*(?P<a>[+−-]?\d+(?:\.\d+)?)\s*"
        r"(?P<unit>%|mV|V|mA|A|mAh|Ah|mm|µm|nm|°C|K|s)"
        r"\s+vs\.?\s+[≈~∼]?\s*(?P<b>[+−-]?\d+(?:\.\d+)?)\s*(?P=unit)\s*[）)]",
        re.I,
    )
    for item in recommended:
        if not item.get("recommended") or item.get("manual_check"):
            continue
        for key in ("comment_zh", "comment_en"):
            text = item.get(key, "")
            for match in pattern.finditer(text):
                if re.search(r"(?:no|not|并非|没有|不)\s*$", text[:match.start()], re.I):
                    continue
                a, b = (float(match[k].replace("−", "-")) for k in ("a", "b"))
                lower = match["direction"].lower() in {"更低", "更小", "较低", "较小", "lower", "smaller"}
                if (lower and a > b) or (not lower and a < b):
                    item.update(recommended=False, audit_status="uncertain",
                                manual_check="比较方向与括号内数值顺序不一致，请对照原文核对组别、数值与单位。")
                    break
