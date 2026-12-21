"""Track manuscript-specific tests from planning to the final shortlist."""
from . import review_iteration

AXES = ("design", "mechanism", "measurement", "calculation", "generalization", "novelty", "reporting")
PLAN = (
    " Before reviewing, map the main conclusion to 3-5 independent, answerable research questions. "
    "Return research_questions as an array of {axis, question_zh, test_zh, page}. axis must be one of "
    + ", ".join(AXES) + ". Use short Chinese for both strings. Each question should name a specific claim, "
    "choice or causal contrast. test_zh identifies a concrete observation or falsifying test separating two "
    "plausible answers. page is a supplied preview page for this claim. Prioritize the actual intervention, "
    "measurement basis, credible rival, and transfer to intended use. Adapt to the article type. These are "
    "questions to test, not accusations or a list of desired experiments."
)
READ = (
    " Start from research_questions, not a list of reporting standards. Work through each applicable test "
    "against the manuscript. Identify what the authors actually did to answer it and the strongest remaining "
    "specific doubt. Try to falsify that doubt with their other data. For each surviving finding give the "
    "actual comparison and why the answer could change the inference. Do not infer absence from a preview. "
    "Keep new problems outside this plan when justified. Never invent issues to populate categories."
)
RANK = (
    " Additionally give each ranked item an axis from " + ", ".join(AXES) +
    " and question_id (integer id from research_questions if it tests that exact question, 0 otherwise). "
    "Rate each finding by what changes if it is true. Preserve a question about an independent source of "
    "bias even if another addresses the same figure. Check if questions require different answers. "
    "A specific challenge to the operational definition of an outcome, controls, sampling or mechanistic "
    "interpretation can be as important as a discrepancy in a table. Never inflate impact to fill an axis."
)
FINAL = (
    " Answer the research questions using evidence, not the planning hypotheses. For each supported "
    "central or material question consider its strongest representative before selecting a second "
    "consequence of a different question. A cluster of similar criticisms can crowd out the main "
    "scientific issue. Prefer concrete author-answerable tests to generic sensitivity requests. "
    "Protect distinct failures of identification, interpretation, measurement or validation. "
    "No quota by category. Suppress a candidate explicitly contradicted by the full paper."
)


def parse(raw, pages):
    result, seen = [], set()
    for row in raw[:10] if isinstance(raw, list) else ():
        if not isinstance(row, dict) or row.get("axis") not in AXES:
            continue
        q, t, page = row.get("question_zh"), row.get("test_zh"), row.get("page")
        if not all(isinstance(v, str) and 4 <= len(v.strip()) <= 220 for v in (q, t)):
            continue
        if type(page) is not int or page not in pages or q.strip() in seen:
            continue
        result.append(dict(id=len(result)+1, question_zh=q.strip(), test_zh=t.strip(), page=page, axis=row["axis"]))
        seen.add(q.strip())
        if len(result) == 5:
            break
    return result


def tag(target, row, questions):
    if target["kind"] != "core":
        return {}
    qid, axis = row.get("question_id"), row.get("axis")
    info = {}
    if type(qid) is int and 1 <= qid <= len(questions):
        info["question_id"] = qid
        target["research_question"] = questions[qid-1]["question_zh"]
        if axis not in AXES:
            axis = questions[qid-1]["axis"]
    if axis in AXES:
        info["research_axis"] = axis
    target.update(info)
    return info


def axis(item):
    return item.get("research_axis") or item.get("priority_check", {}).get("axis")


def _sound(item):
    return (review_iteration._eligible(item) and item.get("impact") in ("central", "material")
            and not item.get("editor_hold") and item.get("comment_en") and item.get("comment_zh"))


def order_omissions(pool, active, issues):
    """First inspect questions without a representative. Preserve ties from the prior audit."""
    seen = {issues[i].get("question_id") for i in active}
    axes = {axis(issues[i]) for i in active}
    def key(i):
        item = issues[i]
        return (not item.get("question_id") or item["question_id"] in seen,
                not axis(item) or axis(item) in axes, review_iteration.priority(item))
    return sorted(pool, key=key)


def protect(issues, eligible, selections, reply, plan, coverage):
    """Before all final checks, recover a high-confidence gap when the selection check missed it."""
    questions = plan.get("research_questions", [])
    if not questions:
        return selections
    state = coverage["question_review"] = {"changes": [], "questions": []}
    if reply.get("recommendation") not in ("major_revision", "minor_revision", "reject"):
        return selections
    active = [i for i in selections if issues[i]["kind"] == "core"][:7]
    if not active:
        return selections
    reserves = [e["index"] for e in eligible if e["index"] not in active]
    for i in order_omissions(reserves, active, issues):
        if len(state["changes"]) >= 2:
            break
        item = issues[i]
        q = item.get("question_id")
        check = item.get("priority_check", {})
        if (not q or not _sound(item) or check.get("basis") != "supported"
                or check.get("impact") not in ("central", "material")
                or "central" not in (check["impact"], item["impact"])
                or item.get("selection_check", {}).get("action") in ("hold", "covered")
                or (reply["recommendation"] == "minor_revision" and item["severity"] == "major")):
            continue
        occupied = [issues[j].get("question_id") for j in active]
        if q in occupied or any(issues[j]["quote"] == item["quote"] for j in active):
            continue
        target = None
        if len(active) >= 7:
            # Never displace the leading issue, a distinct question or a substantive major finding.
            for j in reversed(active[1:]):
                prev = issues[j]
                if (prev.get("question_id") and occupied.count(prev["question_id"]) > 1
                        and prev.get("impact") == "local" and prev["severity"] == "minor"
                        and prev.get("priority_check", {}).get("impact") not in ("central", "material")
                        and not prev.get("selection_check", {}).get("applied")):
                    target = j
                    break
            if target is None:
                continue
            active.remove(target)
            issues[target]["selection_reason"] = "同一研究问题已有代表，优先保留另一项有原文支持的关键问题。"
        active.append(i)
        item["question_recovered"] = True
        state["changes"].append({"index": i, "target": target, "question_id": q})
    return active + [i for i in selections if issues[i]["kind"] != "core"]


def finish(plan, issues, selected, coverage):
    questions = (plan or {}).get("research_questions", [])
    state = coverage.get("question_review")
    for item in issues:
        if axis(item) in AXES:
            item["research_axis"] = axis(item)
    if not state or not questions:
        return
    # Only break ties among equally well-supported, equally consequential comments.
    used, pending, ordered = set(), list(selected), []
    while pending:
        def key(row):
            group = row.get("question_id")
            return (*review_iteration.priority(row)[:2], bool(group and group in used),
                    row.get("recommendation_rank", 999))
        item = min(pending, key=key)
        pending.remove(item)
        ordered.append(item)
        used.add(item.get("question_id"))
    state["moved"] = sum(a is not b for a, b in zip(selected, ordered))
    selected[:] = ordered
    for i, item in enumerate(selected):
        item["recommendation_rank"] = i
    for change in state["changes"]:
        change["retained"] = bool(issues[change["index"]].get("recommended"))
    for q in questions:
        related = [i for i, item in enumerate(issues) if item.get("question_id") == q["id"]]
        retained = [i for i in related if issues[i].get("recommended")]
        merged = [issues[i]["included_in"] for i in related if "included_in" in issues[i]]
        retained.extend(i for i in merged if i not in retained)
        reserve = [i for i in related if not issues[i].get("recommended") and "included_in" not in issues[i] and _sound(issues[i])]
        if not retained:
            for i in reserve:
                issues[i]["question_gap"] = True
        state["questions"].append(dict(**q, related=related, selected=retained, reserve=reserve))

