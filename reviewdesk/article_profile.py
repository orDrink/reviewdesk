"""Shared article-type routing for reading and editorial review."""
import re

LABELS = {"research": "原创研究", "review": "叙述性综述", "systematic": "系统综述 / Meta 分析"}
REVIEWS = {"review", "systematic"}


def detect(source, selected="auto", title=""):
    if selected in LABELS:
        return selected
    # Only use self-identification around the title/abstract. A citation to
    # another review, especially in the bibliography, is not a genre signal.
    opening = " ".join(str(v)[:6000] for v in list(source.values())[:4])[:9000]
    opening = re.split(r"(?im)^\s*(?:references|bibliography|参考文献)\s*$", opening)[0]
    text = " ".join(opening.lower().split())
    heading = " ".join((str(title or "") + " " + text[:500]).lower().split())
    if (re.search(r"\b(systematic (?:literature )?review|meta[- ]analysis|scoping review)\b|系统(?:性)?(?:综述|评价)|荟萃分析|meta[ -]?分析", heading)
            or re.search(r"\b(?:this|our|we (?:conducted|performed|present) a) (?:systematic (?:literature )?review|meta[- ]analysis|scoping review)\b|本(?:研究|文)采用系统综述", text)):
        return "systematic"
    if (re.search(r"\b(?:a|an|the) (?:\w+[- ]? ){0,3}(?:review|survey)\b|(?:综述|研究进展)", heading)
            or re.search(r"\b(?:(?:this|our|present) (?:critical |narrative |literature )?(?:review|survey)\b|we (?:critically |systematically )?(?:review|survey)\b|(?:are|is) (?:critically |systematically )?reviewed\b)|本文.{0,25}(?:综述|回顾|梳理)|本综述", text)):
        return "review"
    return "research"


def guidance(kind):
    if kind not in REVIEWS:
        return ""
    return (
        " This manuscript synthesizes published studies. Treat experiments as cited work unless the authors "
        "explicitly report their own data. Evaluate scope, representativeness, conceptual contribution relative "
        "to prior reviews, conflicting sources, comparability of conditions and strength of synthesis. "
        "Trace broad claims to named examples and exceptions across sections. Do not request new experiments, "
        "raw data or replication of cited studies. A literature gap is not a flaw by itself. "
        "Never invent missing references or assume priority from a 'first' claim. "
        + ("For this systematic/scoping review assess databases, dates, eligibility, screening and bias. "
           "For pooled estimates assess effect definitions, heterogeneity and sensitivity where applicable."
           if kind == "systematic" else
           "This is a narrative review. Do not impose a systematic search protocol, PRISMA or meta-analysis.")
    )


FRONTIER = (
    " For frontier/novelty questions give an overall calibrated judgment first. Separate timeliness of "
    "the topic from originality of the article. Contrast earlier reviews described by the paper with its "
    "actual organizing framework, conflicting evidence, limitations, and testable outlook. Use concrete "
    "examples from multiple sections and page citations. Recent dates alone are not novelty. No external "
    "search was performed in this dialogue. State which priority claims still require external verification."
)


def review_prompt(kind, focus):
    emphasis = {
        "methods": "Examine how studies were selected, grouped and compared, including divergent methods.",
        "results": "Test the synthesis, disagreements, applicability boundaries and outlook against cited evidence.",
    }.get(focus, "Evaluate both literature coverage and the synthesis across sections, including exceptions.")
    return guidance(kind) + emphasis + (
        " The outline is provisional. Do not diagnose omissions from an excerpt or an extraction defect. "
        "Return JSON synopsis (up to 400 characters in requested language, including contribution, "
        "limitations and counterevidence), issues (zero to five material concerns, one root cause each). "
        "Include page (physical integer), quote (unique verbatim contiguous source phrase), category, "
        "severity (major or minor), kind (core or presentation), comment_zh and comment_en "
        "(same concise finding, specific evidence and consequence), optional request_zh and request_en. "
        "Separate requests from comments. Include comment in requested language for other languages. "
        "Prefer a paired example or counterexample with an exact supporting quotation."
    )


SYNTHESIS = (
    " For reviews, prioritize misrepresentation of cited evidence, unsupported generalization, conflicting "
    "conditions and missing conceptual synthesis above isolated reporting details. Judge revision severity "
    "by how much the synthesis or scope must change. In overview use contribution for novelty vs prior reviews, "
    "design for selection, coverage and comparability, inference for conflicts and limits, priorities for "
    "the highest-impact changes. Do not apply original experimental study criteria."
)

