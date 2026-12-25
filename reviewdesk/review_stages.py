"""Structured, general-purpose review. No access to the manuscript library or personal history."""
from collections import Counter
from . import review_design
from decimal import Decimal
from threading import Lock
import re

from . import review_context, review_evidence, review_discovery, review_links

DEPTHS = {"quick", "standard", "deep"}
PASSES = {
    "replication": "Check the concrete steps required to reproduce and interpret the result.",
    "science": "Assess the central claim independently of the technical review.",
    "integrated": "Check design, methods, equations, numerical results, tables, alternatives and strength of conclusions together.",
    "methods": "Focus on study design, identification, independence, comparison fairness, reproducibility and alternative explanations.",
    "quantitative": "Independently work through equations and numerical claims. Check units, derivatives, signs, boundary conditions, "
                    "conservation, transformations and recalculated differences. For theoretical work check proof steps. "
                    "Give the conflicting numbers or symbols where supported. Never infer faulty code from a typeset expression.",
    "results": "Check tables and plots against the conclusions, tied rankings at reported precision, uncertainty, "
               "measured versus extrapolated quantities, transferability and whether the evidence supports causation.",
}

PRECISION = (
    "Never turn a device model or an unspecified sample count into a claim that exactly one specimen was tested. "
    "Do not conflate different hardware scenarios, a bound with a point estimate, or a hypothetical conversion "
    "with a measurement. Before alleging a contradiction, check whether the compared quantities have the same "
    "definition, population, unit, time basis and condition. A shared protocol does not imply shared observations. "
    "Do not assert that a superscript or transpose was omitted when the extraction may have displaced it."
)


def table_pairs(block):
    """Flag adjacent labelled rows that share some printed values, without inferring a ranking."""
    candidates = []
    for part in block:
        previous = None
        for line in part["text"].splitlines():
            cells = re.split(r"\s{2,}|\t", line.strip())
            if not 3 <= len(cells) <= 12 or len(cells[0]) > 40 or not re.search(r"[^\W\d_]", cells[0]):
                previous = None
                continue
            values = cells[1:]
            if previous and len(previous) == len(cells) and previous[0] != cells[0]:
                shared = [k for k, v in enumerate(values, 1)
                          if previous[k] == v and re.fullmatch(r"[-+−]?\d+(?:\.\d+)?%?", v)]
                if shared:
                    candidates.append({"page": part["page"], "rows": ["  ".join(previous)[:180], line[:180]],
                                       "equal_columns_counting_label_as_1": [k+1 for k in shared]})
            previous = cells
    return sorted(candidates, key=lambda item: -len(item["equal_columns_counting_label_as_1"]))[:5]


def quantitative_leads(block):
    """Mechanical comparisons to investigate, never evidence of a flaw on their own."""
    leads = []
    for part in block:
        text, page = part["text"], part["page"]
        # Compare a mean in prose to a possible total only if the row's sample
        # count is repeated nearby. The reviewer must check units and population.
        for row in re.finditer(r"(?m)^(\d[\d,]{1,11})[ \t]{2,}(\d[\d,]{0,13}(?:\.\d+)?)\b", text):
            count, total = (Decimal(s.replace(",", "")) for s in row.groups())
            if not (count > 1 and total > 0):
                continue
            nearby = " ".join(text[max(0, row.start()-1800):row.start()].split())
            match = re.search(r"(?<![\d,.])" + re.escape(row[1]) + r"(?!\d).{0,290}?"
                              r"(?:\baverage\b|\bmean\b|平均)[^\d.]{0,36}(\d{1,10}(?:\.\d{1,8})?)\b", nearby, re.I)
            if not match:
                continue
            mean = Decimal(match[1])
            product = mean * count
            if abs(total - product) > count * Decimal(1).scaleb(mean.as_tuple().exponent) / 2 and (
                    total / 2 < product < total * 2):
                leads.append({"page": page, "passage": match[0], "row_prefix": row[0],
                              "if_same_units_and_population": f"{count} × {mean} = {product} vs {total}"})
            if len(leads) >= 6:
                return leads
        # Point the equation reader at definitions that are often far from
        # the formula. The raw expressions remain available in the source.
        for pattern, kind in (
            (r"(?:direction|sign convention|defined as|taken as|defined to be|取为|方向为).{0,22}?(?:negative|positive|正|负)", "sign"),
            (r"(?:state (?:vector|variable)|状态向量|状态变量).{0,48}?\[[^\]]{2,90}\]", "component order"),
        ):
            match = re.search(pattern, " ".join(text.split()), re.I)
            if match:
                leads.append({"page": page, "check": kind,
                              "passage": " ".join(text.split())[max(0,match.start()-70):match.end()+25]})
    return leads[:6]


class Usage:
    """Aggregate request counts and reported tokens only. Never store request data."""
    def __init__(self):
        self.lock = Lock()
        self.tasks = {}

    def record(self, task, usage, seconds, provider=None):
        with self.lock:
            # A stage may run on both providers at the same time.
            row = self.tasks.setdefault((task, provider), Counter())
            row["requests"] += 1
            row["request_ms"] += round(seconds * 1000)
            if not isinstance(usage, dict):
                return
            def valid(value):
                return type(value) is int and value >= 0
            inp, out = usage.get("prompt_tokens"), usage.get("completion_tokens")
            if valid(inp) and valid(out):
                row["reported"] += 1
                row["input"] += inp
                row["output"] += out
                row["total"] += inp + out
                details = usage.get("prompt_tokens_details")
                hit = usage.get("prompt_cache_hit_tokens")
                if not valid(hit) and isinstance(details, dict):
                    hit = details.get("cached_tokens")
                if valid(hit) and hit <= inp:
                    row["cached"] += hit
                details = usage.get("completion_tokens_details")
                if isinstance(details, dict) and valid(details.get("reasoning_tokens")):
                    row["reasoning"] += details["reasoning_tokens"]

    def summary(self):
        with self.lock:
            totals = Counter()
            by_provider, stages, breakdown = {}, {}, {}
            for (task, provider), row in self.tasks.items():
                totals.update(row)
                stages.setdefault(task, Counter()).update(row)
                if provider:
                    by_provider.setdefault(provider, Counter()).update(row)
                    breakdown.setdefault(task, {})[provider] = dict(row)
            return {**totals, "stages": {name: dict(row) for name, row in stages.items()},
                    "stage_providers": breakdown,
                    "providers": {k: dict(v) for k, v in by_provider.items()}}


def _str(value, size=220):
    return value.strip()[:size] if isinstance(value, str) else ""


def _numbers(raw, allowed, limit=12):
    if not isinstance(raw, list):
        return []
    return list(dict.fromkeys(n for n in raw if type(n) is int and n in allowed))[:limit]


def outline(client, call, source, roles, large):
    from . import research_questions, article_profile
    guide = article_profile.guidance(getattr(client, "article_type", None))
    solo = large and getattr(client, "extended", False) and not getattr(client, "hybrid", False)
    # A compact index for long submissions, not a substitute for reviewing every block.
    limit = 38000 if large else 5200
    pages = list(source)
    count = min(len(pages), 100 if large else 16)
    chosen = [pages[round(i * (len(pages) - 1) / max(1, count - 1))] for i in range(count)]
    size = limit // max(count, 1)
    excerpts = []
    for n in chosen:
        text = " ".join(source[n].split())
        raw = text.encode()
        if len(raw) > size:
            text = raw[:size*2//3].decode(errors="ignore") + " […] " + raw[-size//3:].decode(errors="ignore")
        excerpts.append({"page": n, "role": roles[n], "excerpt": text})
    result = call(client, {
        "task": "study_map", "source": excerpts,
        "instruction": "Use these potentially incomplete page previews only for planning. Return JSON with objective, "
        "article_type (review for a survey or literature synthesis, experiment, theory, or other), "
        "design, main_claim, assumptions (each a short Chinese string <= 100 characters). Distinguish claims from "
        "measured results. Do not review or infer missing information yet. Provide priority_pages, a ranked array "
        "of up to 12 integer PDF page numbers to visually check consequential equations, method and result tables "
        "and key figures. Prefer actual content over references to figures. Never invent numbers."
        + (guide + " Map scope, coverage and synthesis in design. Identify comparative tables and taxonomies."
           if guide else (review_discovery.PLAN if large else "") + (research_questions.PLAN if solo else "")),
    }, lambda d: bool(_str(d.get("objective")) and _str(d.get("main_claim"))),
        max_tokens=2250 if solo else 1550 if large else 1100)
    questions = result.get("replication_questions")
    questions = [_str(q, 160) for q in questions if _str(q)][:5] if large and isinstance(questions, list) else []
    research = research_questions.parse(result.get("research_questions"), chosen) if solo else []
    return {**({"research_questions": research} if research else {}),
            "replication_questions": questions, **{k: _str(result.get(k), 180) for k in ("objective", "design", "main_claim", "assumptions")},
            "article_type": result.get("article_type") if result.get("article_type") in ("review","experiment","theory") else "other",
            "priority_pages": _numbers(result.get("priority_pages"), source), "preview_pages": chosen}


def _nearby(text, quote, cap):
    value = " ".join(text.split())
    pos = value.lower().find(" ".join(quote.split()).lower())
    if pos < 0:
        terms = re.findall(r"\w{5,}", quote)
        pos = max((value.lower().find(t.lower()) for t in terms[:3]), default=0)
    start = max(0, min(pos - cap // 3, len(value) - cap))
    return value[start:start+cap]


def _groups(evidence, size):
    for offset in range(0, len(evidence), size):
        yield evidence[offset:offset+size]


def audit(client, call, issues, evidence, source, roles, replies, plan, coverage, depth, progress, supporting, large,
          *, cross=False):
    """Challenge every eligible finding. Incomplete verdicts remain visible for manual review."""
    known = {e["index"] for e in evidence}
    for i, item in enumerate(issues):
        if item["verified"] and (not cross or i in known):
            item["audit_status"] = "unassessed"
    if not evidence:
        return
    checked_pages, response_pages = set(), set()
    from . import article_profile
    guide = article_profile.guidance(getattr(client, "article_type", None))
    size = 9 if large else 4
    # Predictable output sizes. Avoid putting twelve long bilingual corrections
    # in the first request and leaving only one or two checks in the second.
    groups = (len(evidence) + size - 1) // size
    size = (len(evidence) + groups - 1) // groups
    for group in _groups(evidence, size):
        ids = {it["index"] for it in group}
        progress(f"逐条核查依据与反证（{len(group)} 条）")
        bound = "grounding" in coverage and not cross
        leads = review_context.cross_checks(group, source, replies, roles=roles,
                                            budget=11100 if bound else 14000 if large else 3500)
        refs = []
        for e in group:
            n = e["page"]
            checked_pages.update(ref["page"] for ref in e.get("linked_sources", []))
            refs.append({**e, "context": _nearby(source[n], e["quote"], 1200 if large else 420),
                         "role": roles[n]})
        for entry in leads:
            checked_pages.add(entry["page"])
            if entry["page"] in replies:
                response_pages.add(entry["page"])
        payload = {
            "task": "challenge_findings", "findings": refs, "leads": leads, "study": plan,
            "other_candidates": [{"index": e["index"], "comment": e["comment"][:180]} for e in evidence
                                 if e["index"] not in ids][:24 if large else 6],
            "supplements": supporting or [],
            "instruction": "Take the author's strongest defensible position. Independently check each finding against "
            "its text and any leads, including same-page context, late methods, appendix and other_candidates. "
            "Check whether the specific quoted observation and surrounding or cross-page text support the "
            "proposed question. If the anchor is unrelated, mark uncertain. "
            "A lead may apply to several indices (also_for). A response or synopsis is not proof of a correction. "
            "Check units, numeric comparisons, sign and order with explicit arithmetic where possible. "
            "If the paper discloses a limitation, consider whether the conclusion still exceeds it. "
            "For alternative explanations, distinguish an unproven mechanism from a disproven one. "
            "Keep material, article-specific concerns even when rephrasing is needed. "
            "Check claims of missing controls one arm at a time, including synonyms and combinations. "
            "If any component is reported, narrow the claim to the untested comparison. Distinguish a change "
            "from an absolute value, a hypothesis from a demonstrated effect and equivalent inequalities. "
            "Differentiate no evidence, limited evidence and contrary evidence. Treat a conflict in printed notation "
            "as a clarification unless verified as an implementation error. Never infer absence just from excerpts. "
            "Return JSON checks, exactly one object per finding with index (original integer), verdict "
            "(keep, narrow, duplicate, refuted or uncertain), basis_zh (short concrete justification), "
            "duplicate_of (earlier integer index only for the same root cause), and evidence_page and evidence_quote "
            "(exact continuous source words, 10-120 characters, required to refute). "
            "For narrow, supply corrected comment_en and comment_zh retaining the original concern but removing unsupported "
            "clauses. A narrower, supported concern is preferable to an exaggerated claim. Do not invent new issues. "
            + (guide + " Withhold requests for new lab work and unsupported claims of missing literature."
               if guide else PRECISION + (review_discovery.AUDIT if large else "")),
        }
        if guide and any(item.get("public_comparison") for item in refs):
            from . import literature
            payload["instruction"] += literature.CAUTION
        if large and not guide:
            payload["instruction"] += review_links.CHECK
            if any(issues[i].get("design_check") for i in ids):
                payload["instruction"] += review_design.CHECK
            payload["instruction"] += (
                " A duplicate must be resolved by the same evidence or control. Keep two independent "
                "questions about one claim when answering one would not resolve the other. If only an "
                "overstatement fails, preserve the residual scientific test with a narrow verdict.")
            if any(item.get("public_comparison") for item in refs):
                from . import literature
                payload["instruction"] += literature.CAUTION
            payload["instruction"] += (
                " Keep basis_zh under 65 Chinese characters. For a narrowed question preserve "
                "the contested choice, comparator, endpoint, actual test conditions and scientific effect. "
                "Never delete the distinguishing measurement or threshold just to shorten. Aim for <=100 Chinese characters and "
                "<=50 English words. Avoid changing a validity question into a request for settings.")
            payload["printed_table_checks"] = coverage.get("table_checks", [])
            payload["figure_clues"] = coverage.get("figure_clues", [])
            for r in refs:
                r["figures_to_check"] = issues[r["index"]].get("figure_pages", [])
        payload["instruction"] += review_evidence.RULES + (
            " For each finding identify strongest contrary evidence before deciding. Withhold unsupported "
            "negative claims as uncertain. Merge issues sharing the same mechanism, not independent errors.")
        from . import review_followup
        payload["instruction"] += review_followup.RULE + (
            " Return refuted with the answering evidence_page and evidence_quote for redundant requests,"
            " narrow for a partly answered request.")
        gaps = [e for e in group if review_followup.QUESTION.search(e["comment"])]
        if gaps:
            extra = review_followup.passages(source, gaps, 9000 if large else 2600)
            payload["possible_answers"] = extra
            checked_pages.update(r["page"] for r in extra)
        if bound:
            from . import review_grounding
            payload["instruction"] += review_grounding.AUDIT
        if any(r.get("unverified_image") for r in refs):
            payload["instruction"] += (
                " For unverified_image, the panel could not be bound to its caption. Disregard all "
                "visual interpretations. Keep only independently supported text claims. If an inference "
                "depends on reading that plot, mark uncertain or narrow to what the text alone establishes.")
        if any(r.get("experiment") for r in refs):
            payload["instruction"] += (
                " Check the experiment records against the actual words before deciding. They are fallible "
                "hypotheses, not independent facts. Distinguish controls, time points, specimen and normalization. "
                "If a figure appears to answer an absence claim, narrow to the remaining uncertainty. "
                "Check what is manipulated, what co-varies and whether a competing mechanism could "
                "explain the effect. Distinguish a possible explanation from a demonstrated cause. "
                "Treat a conflict based only on a plot reading as uncertain. Never refute from it alone.")
        if cross:
            payload["instruction"] += (
                " You are checking an independent reader's draft. Challenge the claim rather than its wording. "
                "Preserve substantial, independently grounded concerns even if they only require a narrower scope. "
                "If an author acknowledges a limitation, assess its consequence for the claimed result. "
                "Do not mark a distinct concern as duplicate for merely addressing the same section. "
                "Use exact text and its physical page, never invent an offset or treat a retrieval hit as proof.")

        def valid(data):
            rows = data.get("checks")
            return isinstance(rows, list) and {row["index"] for row in rows if isinstance(row, dict)
                    and type(row.get("index")) is int} >= ids

        result = call(client, payload, valid, max_tokens=3800)
        for key in ("split_batches", "incomplete_checks"):
            if result.get(key):
                coverage[key] = coverage.get(key, 0) + result[key]
        seen = set()
        for row in result["checks"]:
            idx = row.get("index") if isinstance(row, dict) else None
            if type(idx) is not int or idx not in ids or idx in seen:
                continue
            seen.add(idx)
            target = issues[idx]
            verdict = _str(row.get("verdict"))
            n, quote = row.get("evidence_page"), _str(row.get("evidence_quote"), 240)
            if type(n) is int and n in source and len(quote) >= 10 and " ".join(quote.split()).casefold() in " ".join(source[n].split()).casefold():
                target["audit_page"] = n
                target["audit_quote"] = quote
            if verdict == "refuted":
                if target.get("audit_quote"):
                    target["contradicted"] = True
                else:
                    verdict = "uncertain"
            elif verdict == "duplicate":
                other = row.get("duplicate_of")
                if (type(other) is int and other in known and other < idx and
                        issues[other].get("audit_status") in ("keep", "narrow")):
                    target["duplicate_of"] = other
                else:
                    verdict = "uncertain"
            elif verdict == "narrow":
                zh, en = _str(row.get("comment_zh"), 450), _str(row.get("comment_en"), 650)
                if not (zh and en):
                    verdict = "uncertain"
                else:
                    original = zh if target["comment"] == target["comment_zh"] else en
                    target.update(comment_zh=zh, comment_en=en, comment=original)
            elif verdict != "keep":
                verdict = "uncertain"
            target.update(audit_status=verdict, audit_basis=_str(row.get("basis_zh")))
            if cross:
                target["checked_by"] = client.provider
    coverage["cross_check_pages"] = sorted(checked_pages)
    coverage["response_excerpt_pages"] = sorted(response_pages)
    coverage["audit_counts"] = dict(Counter(i["audit_status"] for i in issues if i.get("audit_status")))


def decision_check(client, call, chosen, plan, source, large):
    """An independent editor sees retained evidence, not the model's original decision."""
    result = call(client, {
        "task": "editor_check", "study": plan,
        "evidence": [{**{k: item.get(k) for k in ("comment_en", "comment_zh", "page", "quote", "kind",
                                                 "severity", "audit_basis", "audit_quote")},
                      "index": idx, "context": _nearby(source[item["page"]], item["quote"], 1300 if large else 360)}
                     for idx, item in enumerate(chosen)],
        "instruction": "Act as an independent editor. Assess the remedy for the strongest retained concern. "
        "Return JSON with remedy (minor, reanalysis, redesign, unclear), reason_zh and reason_en. Reserve redesign "
        "for a central claim that cannot be supported by correction, reanalysis or narrowing the claim. "
        "Check the final bilingual wording against the context and prior audit. Return hold_indices, an array "
        "of zero-based indices to withhold for manual review because of an unsupported added assertion, a "
        "contradiction, a material translation mismatch or erroneous calculation. Missing context alone is not "
        "a contradiction. Assess only remaining evidence. No decision based on counts. Do not add new evidence.",
    }, lambda d: _str(d.get("remedy")) in {"minor", "reanalysis", "redesign", "unclear"}, max_tokens=900)
    def concise(text):
        text = _str(text, 1200)
        if len(text) <= 320:
            return text
        first = re.split(r"(?<=[。！？])|(?<=[.!?])\s+", text, maxsplit=1)[0]
        return first if len(first) <= 320 else text[:319] + "…"
    return {**{k: concise(result.get(k)) for k in ("remedy", "reason_zh", "reason_en")},
            "hold_indices": _numbers(result.get("hold_indices"), range(len(chosen)))}


def guard_decision(reply, chosen, coverage, editor=None):
    original = reply["recommendation"]
    major = any(i["severity"] == "major" and i["kind"] == "core" for i in chosen)
    replacement, zh, en = None, "", ""
    if any(coverage.get("answer_check", {}).get(k) for k in ("held", "partial")):
        replacement, zh, en = ("undecided", "上下文复核调整了部分意见，请根据保留意见重新判断。",
                                "Reassess the decision using the findings retained after context review.")
        reply = {**reply, "overview": {}, "confidential_comments": "", "summary": "",
                 "summary_zh": zh, "summary_en": en, **reply.get("context_summary", {})}
    elif coverage.get("comparison_check", {}).get("held") or coverage.get("balance_holds"):
        # Do not repeat a potentially false allegation in the original rationale or overview.
        replacement, zh, en = ("undecided", "核心意见有事实依据待核查，请核对原文后决定。",
                                "Check flagged premises against the manuscript before deciding.")
        reply = {**reply, "overview": {}, "confidential_comments": ""}
    elif editor and editor.get("hold_indices"):
        replacement, zh, en = "undecided", "定稿核查发现存疑表述，已移回候选区，请人工确认。", "Some final claims require manual verification."
    elif not chosen and original in {"reject", "major_revision"}:
        replacement, zh, en = "undecided", "没有保留支持负面决定的关键意见。", "No retained finding supports this decision."
    elif original in {"reject", "major_revision"} and not major:
        replacement, zh, en = "minor_revision", "仅保留次要意见，建议核对后小修。", "Only minor findings remain after review."
    elif major and original in {"accept", "minor_revision"}:
        replacement, zh, en = "undecided", "推荐决策与主要意见不一致，请人工复核。", "A major finding conflicts with the recommendation."
    elif editor and ((original == "reject" and editor["remedy"] != "redesign") or
                     (original == "major_revision" and editor["remedy"] != "reanalysis")):
        replacement, zh, en = "undecided", "两轮判断对修改幅度存在分歧，请人工复核。", "The two assessments disagree on the extent of revision."
    elif (original == "accept" and (coverage.get("missing_pages") or coverage.get("truncated_pages") or
          coverage.get("unindexed_pages") or coverage.get("unseen_figure_pages") or
          coverage.get("ocr_failed_pages") or coverage.get("audit_counts", {}).get("uncertain"))):
        replacement, zh, en = "undecided", "仍有未核读的证据，请确认后再决定接收。", "Some evidence still needs manual verification."
    if replacement:
        coverage["decision_adjustment"] = {"from": original, "to": replacement, "reason": zh}
        reply = {**reply, "recommendation": replacement, "decision_reason": "",
                 "decision_reason_zh": zh, "decision_reason_en": en}
    return reply

