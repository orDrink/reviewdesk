"""Independent replication questions and candidate history. No access to stored reviews."""

from collections import Counter



PLAN = (
    " Identify the key choices whose validity must be justified even if the methods are entirely "
    "reproducible. For each, consider a credible alternative and the outcome that would distinguish it."
    " Additionally provide replication_questions, an array of up to five short Chinese questions a "
    "specialist would need to resolve before relying on this paper. Use exact names of materials, "
    "comparators, measurements, operating conditions, models or figure numbers from the page previews. "
    "Ask how a proposed process works, whether a test identifies it, whether a reported comparison has "
    "a physical basis, and what a practitioner needs to reproduce it. Do not imply a flaw. Avoid checklists."
)

READ = (
    "Imagine you have replicated every step. Which choices or mechanisms still require a scientific "
    "explanation? For at least the first issue when justified, identify such a question. Focus on "
    "the basis of the selected conditions and whether scaling the procedure or changing realistic "
    "conditions would invalidate the result. Keep at most one purely missing-settings issue. "
    "Review the original source as a researcher about to reproduce and build on the experiments or analysis. "
    "Do not write a general assessment. Work from specific details a practitioner might question. "
    "Trace one decisive figure or dataset through preparation, intervention, instrument, raw signal, "
    "conversion, physical interpretation and the practical application. At which step could the same "
    "result arise for a different reason? Work out the concrete check that would discriminate. "
    "For a material transformation, ask where the species, energy and carriers come from, how products "
    "were identified, when the process should stop, and what remains after repeated operation. "
    "For measurement, test whether preparation itself changes the specimen, whether signal can be "
    "separated from background or artifacts at the actual settings, and whether calibration, scale and "
    "labels allow a reader to reproduce or distinguish the key observation. "
    "For modelling or software, compare the reported parameters with how they were obtained, match the "
    "benchmark conditions and held-out validation to the intended use, and check what the output can "
    "actually identify. For a synthesis, examine whether the compared studies measured the same thing. "
    "Apply only relevant lines of inquiry. Consider each item in questions as an untrusted lead. "
    "Look for an answer before asking. Include a residual, answerable question if a precise method, "
    "specific control condition or figure interpretation matters, even if the main result could stand. "
    "Ask the concrete question a reviewer would send, naming the actual step, expected effect and "
    "consequence. Do not replace it with a broad request for a sensitivity analysis, uncertainty, sample "
    "counts or more experiments. Do not ask for a change to another research project. Do not invent "
    "methods, papers or field conventions. Excerpts and figure text may be incomplete. Never claim "
    "absence from excerpts. Return JSON with synopsis (brief, Chinese) and issues (zero to six distinct "
    "points). For each return page (physical integer), quote (copy 7-16 consecutive words of source prose "
    "on that page verbatim, no ellipses), comment_zh and comment_en (the same concise question and why "
    "it matters, <=95 Chinese characters and <=45 English words), category, kind=core, severity (major "
    "only when the main result is threatened, minor for a specific clarification)."
)

AUDIT = (
    " When a specific question is answerable and matters for interpretation or replication, preserve it "
    "even when it is not fatal. If uncertainty concerns the underlying inference, not the existence of "
    "the quoted observation, narrow to a neutral question anchored to the reported settings. Preserve "
    "the concrete comparison, the exact conditions, the discrepancy and its consequence. Never substitute "
    "a request for routine robustness checks. If the evidence for the question itself is unclear or the "
    "answer could simply be a missing figure label, mark uncertain. Keep questions that the authors "
    "already fully answer out of the shortlist. For narrow include BOTH languages."
)

RANK = (
    " Prefer a precise question about a procedure, physical feasibility, interpretation of a measurement, "
    "or a decisive comparison over generic caveats. A modest but reproducibility-critical question is "
    "material even if it can be addressed in one sentence. Two points that require different answers "
    "should not be merged. Read each actual quoted observation, not just the surrounding excerpts."
)

FINAL = (
    " Check the shortlist for a specific unresolved choice of method, a discriminating observation, "
    "and the limits of the inference. Prefer independent scientific questions over a list of "
    "routine reporting details. A request for an omitted parameter does not cover justification for "
    "choosing the procedure. Only call two issues merged if the retained wording actually addresses "
    "both. Do not discard a specific alternative explanation because the overview mentions it."
    " Select by index only. Do not supply final_comments. The verified bilingual wording is preserved "
    "verbatim. Check the actual observation in each quote. Select independent, consequential questions "
    "and useful clarifications even when they are minor. Avoid spending every slot on a single type of "
    "concern. Preserve concrete protocol, mechanism and comparison questions over generic caveats. "
    "Do not include a finding that needs correction. Never write a new allegation in the overview. "
    "Include excluded_reasons, an array of {index, reason_zh} for unselected findings with a brief "
    "specific reason in Chinese. Never use candidate counts to infer a decision."
)


def sample(source, roles, budget):
    """Share one bounded read across all blocks. Include the middle of long physical pages."""
    if sum(len(t.encode()) + 96 for t in source.values()) <= budget:
        return [{"page": n, "role": roles[n], "text": text} for n, text in source.items()]
    pages = list(source)
    count = min(len(pages), max(1, budget // 1050))
    selected = [pages[round(i * (len(pages)-1) / max(1, count-1))] for i in range(count)]
    limit = budget // max(1, count) - 96
    out = []
    for n in selected:
        raw = source[n].encode()
        if len(raw) > limit:
            # Independent from the head and tail excerpts in the scientific read.
            mid = len(raw) // 2
            raw = raw[mid-limit//2:mid-limit//2+limit]
        out.append({"page": n, "role": roles[n], "text": raw.decode(errors="ignore")})
    return out


def preserve(issues):
    """A reviewer can inspect the actual verified wording even after editing a draft."""
    for i in issues:
        if not i.get("audit_status"):
            continue
        i["evidence_verdict"] = i["audit_status"]
        for lang in ("zh", "en"):
            i["audited_comment_" + lang] = i.get("comment_" + lang, "")
        if i["audit_status"] == "narrow":
            # Requested actions authored before correction may now contradict the corrected claim.
            i.update(request="", request_en="", request_zh="")


def reasons(reply, ids, issues):
    rows = reply.get("excluded_reasons")
    if not isinstance(rows, list):
        return
    for row in rows:
        if not isinstance(row, dict):
            continue
        ix, why = row.get("index"), row.get("reason_zh")
        if type(ix) is int and 0 <= ix < len(ids) and isinstance(why, str):
            issues[ids[ix]]["selection_reason"] = why.strip()[:170]


def outcome(i):
    if i.get("recommended"):
        return "selected"
    if not i.get("verified"):
        return "location"
    verdict = i.get("evidence_verdict", i.get("audit_status"))
    if verdict in ("uncertain", "duplicate", "refuted", "unassessed"):
        return "audit"
    if i.get("editor_hold") or i.get("manual_check") or i.get("audit_status") == "duplicate":
        return "guard"
    if i.get("impact") == "omit":
        return "ranking"
    return "synthesis"


def trace(issues, coverage, before_dedup):
    """Each parsed candidate has one final disposition independently of user votes."""
    counts = Counter()
    for i in issues:
        stage = outcome(i)
        i["screening_stage"] = stage
        if stage != "synthesis":
            i.pop("selection_reason", None)
        counts[stage] += 1
    coverage["screening"] = dict(parsed=before_dedup, duplicates=before_dedup - len(issues),
                                 candidates=len(issues), by_stage=dict(counts),
                                 replication=sum(i.get("review_pass") == "replication" for i in issues),
                                 replication_selected=sum(i.get("review_pass") == "replication"
                                                          and i.get("recommended", False) for i in issues))

