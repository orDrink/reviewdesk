"""Two isolated first reads followed by reciprocal evidence checks."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

from . import review_stages


OTHER = {"deepseek": "codex", "codex": "deepseek"}
LABELS = {"deepseek": "DeepSeek", "codex": "Codex CLI"}
READ = (
    " Form your own independent review from the supplied paper. Identify its strongest claim and one "
    "alternative explanation or boundary condition before ranking. Test quantitative consistency as well "
    "as design. Check assumptions, comparators, sensitivity, validation and practical consequences. "
    "For a literature review, test the synthesis and comparability across the included studies. "
    "Prioritize issues that would change interpretation over editorial preferences. Do not demand that "
    "a paper address a different question. No generic complaints. Provide concise bilingual findings."
)
MERGE = (
    " These candidates come from two independent readings and have been checked by the other reader. "
    "Use the original paper to adjudicate. Agreement is neither necessary nor sufficient. Deduplicate across "
    "readers by the scientific cause and consequence, not by shared terminology or proximity. Retain important "
    "single-reader findings if substantiated. Preserve distinct threats to validity and applicability even when "
    "a local equation also needs clarification. Never combine unrelated findings. Recheck that the summary "
    "uses actual samples and conditions, not design targets. Do not count votes or refer to the review process."
)


def phases(depth):
    reads = [("deepseek", "integrated"), ("codex", "integrated")]
    if depth == "deep":
        reads.extend([("deepseek", "quantitative"), ("codex", "methods")])
    return reads


def cross_check(readers, call, issues, evidence, source, roles, replies, plan, coverage, depth, progress, supporting):
    """Work on disjoint index sets. Freeze both submissions before starting either audit."""
    for issue in issues:
        if issue["verified"]:
            issue["audit_status"] = "unassessed"
    groups = {name: [e for e in evidence if issues[e["index"]]["reviewer"] == name] for name in OTHER}
    progress("双方已独立完成审读，正在交换候选并核对反证")
    started = monotonic()

    def check(name):
        reviewer = readers[OTHER[name]]
        local = {key: coverage.get(key, []) for key in ("table_checks", "figure_clues")}
        try:
            review_stages.audit(reviewer, call, issues, groups[name], source, roles, replies,
                                plan, local, depth, lambda _: None, supporting, True, cross=True)
        except Exception as exc:
            exc.add_note(LABELS[OTHER[name]] + " 交叉复核")
            raise
        return local

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="review-audit") as pool:
        result = list(pool.map(check, OTHER))
    for key in ("split_batches", "incomplete_checks"):
        total = sum(entry.get(key, 0) for entry in result)
        if total:
            coverage[key] = total
    for key in ("cross_check_pages", "response_excerpt_pages"):
        coverage[key] = sorted({page for entry in result for page in entry.get(key, [])})
    coverage["dual_review"]["audit_seconds"] = round(monotonic() - started, 2)
    coverage["audit_counts"] = dict(Counter(i["audit_status"] for i in issues if i.get("audit_status")))


def finish(issues, coverage):
    summary = coverage["dual_review"]
    for name, other in OTHER.items():
        owned = [i for i in issues if i["reviewer"] == name]
        summary[name] = {
            "proposed": len(owned),
            "verified": sum(i["verified"] for i in owned),
            "checked": sum(i.get("checked_by") == other for i in owned),
            "selected": sum(i["recommended"] for i in owned),
            "verdicts": dict(Counter(i.get("audit_status", "unverified") for i in owned)),
        }

