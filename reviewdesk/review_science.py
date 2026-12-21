"""Keep scientific decisions independent of draft length and wording."""
from . import review_iteration

BALLOT = (
    " Decide scientific merit before drafting, without a quota. Also return action per check: "
    "essential if the specific comparison, falsifier or boundary could change a substantive "
    "conclusion, useful if secondary, weak for unsupported/generic issues, overlap only if "
    "the very same experiment/analysis with the same controls and endpoint would answer both "
    "(supply overlap_with, the other F id). Sharing a mechanism is insufficient. For essential "
    "copy test_en, a distinctive contiguous 3-16 word phrase from finding itself naming the "
    "critical comparison or condition. Do not invent a test. Explain the consequence in reason_zh."
)


def ballot(row, finding, labels):
    action = row.get("action")
    if action not in ("essential", "useful", "weak", "overlap"):
        return {}
    result = {"action": action}
    if action == "overlap":
        other = row.get("overlap_with")
        if not isinstance(other, str) or other not in labels or other == row["id"]:
            return {}
        result["overlap_index"] = labels[other]
    if action == "essential":
        text = review_iteration._plain(row.get("test_en"))
        if 3 <= len(text.split()) <= 16 and text in review_iteration._plain(finding):
            result["test_en"] = text
    return result


def _strong(item):
    c = item.get("priority_check", {})
    return (review_iteration._eligible(item) and not item.get("editor_hold")
            and item.get("impact") in ("central", "material")
            and c.get("impact") in ("central", "material") and c.get("basis") == "supported"
            and c.get("premise") == "grounded" and c.get("action") == "essential"
            and c.get("test_en") and c["test_en"] in review_iteration._plain(item.get("comment_en")))


def freeze(issues, original, coverage, payload):
    if "grounding" not in coverage:
        return
    ordered = sorted((i for i in original if _strong(issues[i])),
                     key=lambda i: issues[i].get("priority_order", len(issues)))
    protected = []
    tests = set()
    for i in ordered:
        test = issues[i]["priority_check"]["test_en"].casefold()
        if test not in tests and len(protected) < 7:
            protected.append(i)
            tests.add(test)
    coverage["science_review"] = dict(protected=protected, restored=[], records=[])
    # Keep internal candidate ids out of both the public prompt and anonymized second check.
    for e in payload["evidence"]:
        if "second_check" in e:
            e["second_check"] = {k:v for k,v in e["second_check"].items() if k != "overlap_index"}
    if protected:
        payload["scientific_priorities"] = [original.index(i) for i in protected]
        payload["instruction"] += (
            " Scientific assessment is complete. Organize the report around scientific_priorities, "
            "retaining these indices and their distinct test conditions unless original evidence "
            "contradicts them. Explain any such veto and return contradicted_indices. Do not replace "
            "a discriminating test with a general theme or omit it for brevity. Use the remaining "
            "slots for complementary questions. Base the overview and decision on retained issues.")


def assemble(issues, eligible, selections, coverage):
    """Restore verified tests before, never after, the final counterevidence checks."""
    state = coverage.get("science_review")
    if not state or not state["protected"]:
        return selections
    offered = {r["index"] for r in eligible}
    selected = [i for i in selections if type(i) is int and i in offered]
    keep = [i for i in state["protected"] if i in offered and _strong(issues[i])]
    state["restored"] = [i for i in keep if i not in selected]
    return list(dict.fromkeys(keep + selected))


def finish(issues, coverage):
    """Snapshot the disposition once. User votes and later edits are never inputs."""
    state = coverage.get("science_review")
    if not state:
        return
    records = []
    for i, item in enumerate(issues):
        if item.get("kind") != "core" or item.get("source") == "manual":
            continue
        check = item.get("priority_check", {})
        test = check.get("test_en", "")
        named = i in state["protected"]
        kept = bool(item.get("recommended"))
        status = item.get("screening_stage")
        verdict = item.get("evidence_verdict", item.get("audit_status"))
        if kept:
            status = "selected"
        elif item.get("contradicted"):
            status = "contradicted"
        elif verdict in ("duplicate", "refuted", "uncertain"):
            status = verdict
        elif item.get("manual_check") or item.get("requires_check") or item.get("editor_hold"):
            status = "guard"
        reason = (item.get("manual_check") or item.get("selection_reason") or
                  item.get("audit_basis") if not kept else None)
        changed = bool(kept and test and test not in review_iteration._plain(item.get("comment_en")))
        reserve = bool(not kept and check.get("action") == "essential" and status in ("ranking","synthesis")
                       and review_iteration._eligible(item) and check.get("premise") != "false")
        if reserve:
            item["science_reserve"] = True
        records.append(dict(index=i, action=check.get("action", "unrated"), test_en=test,
                            protected=named, restored=i in state["restored"], reserve=reserve,
                            status=status, wording_changed=changed, linked=item.get("duplicate_of",check.get("overlap_index")),
                            reason_zh=reason or check.get("reason_zh") or item.get("priority_reason","")))
    state.update(records=records, retained=sum(r["protected"] and r["status"]=="selected" for r in records),
                 reserve=sum(r["reserve"] for r in records))

