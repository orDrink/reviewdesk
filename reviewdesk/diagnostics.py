"""Feedback is constructed from enums and buckets, never a redacted log."""
from . import __version__

CATEGORIES = ("context", "extraction", "translation", "location", "model", "selection", "other")
SIGNALS = {
    "timeout": ("超时", "timeout"),
    "access": ("登录", "额度", "api_key", "401", "403"),
    "rate_limit": ("429", "限流"),
    "connection": ("连接", "网络", "服务暂不可用"),
    "cli_event": ("事件", "turn.completed", "item.error"),
    "output_format": ("输出", "json", "格式"),
    "text_extraction": ("读取", "提取", "ocr"),
}
STAGES = {"reading": ("读取稿件", "提取正文", "ocr"), "translation": ("翻译",),
          "audit": ("复核", "反证", "核查"), "synthesis": ("汇总", "生成审稿意见", "定稿"),
          "screening": ("筛选", "排序"), "review": ("审读", "审稿"), "saving": ("保存成果",)}


def _choice(value, allowed):
    return value if type(value) is str and value in allowed else "unknown"


def _bucket(value):
    if type(value) not in (int, float) or not 0 <= value < 10**10:
        return "unknown"
    return "0" if not value else "1-5" if value <= 5 else "6-20" if value <= 20 else "21-60" if value <= 60 else "61+"


def report(job, review, category, issue=None, where="unknown", expected="unknown"):
    c = review.get("coverage") or {}
    check = c.get("answer_check") or {}
    error = str(job.get("error", "")).casefold()
    code = next((k for k, terms in SIGNALS.items() if any(t in error for t in terms)), "other") if error else "none"
    text = error + " " + str(job.get("message", "")).casefold()
    stage = next((k for k, terms in STAGES.items() if any(t in text for t in terms)), "unknown")
    engine = c.get("review_engine")
    if not engine and job.get("model") == "Codex CLI":
        engine = "codex"
    data = dict(schema=1, app="ReviewDesk", export_version=__version__,
                category=_choice(category, CATEGORIES),
                task=_choice(job.get("mode"), ("full", "translate", "review")),
                state=_choice(job.get("state"), ("completed", "failed", "cancelled", "running", "queued")),
                error_group=code, stage_hint=stage if job.get("state")!="completed" else "finished",
                progress_percent_band=_bucket(100*job["progress"]) if type(job.get("progress")) in (float, int) else "unknown",
                engine=_choice(engine, ("codex", "deepseek", "hybrid", "openai", "local", "ollama")),
                depth=_choice(c.get("review_depth"), ("standard", "deep", "quick")),
                page_count_band=_bucket(c.get("total_pages")),
                request_count_band=_bucket((c.get("api_usage") or {}).get("requests")),
                reading_flags=[k for k in ("missing_pages", "truncated_pages", "unindexed_pages",
                                           "ocr_failed_pages", "ocr_unavailable", "unseen_figure_pages") if c.get(k)],
                answer_check=_choice(check.get("status"), ("ok", "pending", "incomplete", "unavailable")),
                checked_band=_bucket(check.get("checked")), held_band=_bucket(check.get("held")),
                later_evidence_found=bool(check.get("later")), selection_fallback=bool(c.get("selection_fallback")))
    if category == "context":
        data["reviewer_observation"] = dict(
            position=_choice(where, ("same", "later", "earlier", "appendix", "supplement")),
            resolution=_choice(expected, ("answered", "partial", "open")))
    if issue:
        n, a = issue.get("page"), issue.get("audit_page")
        data["finding"] = dict(
            recommended=bool(issue.get("recommended")), located=bool(issue.get("rects")),
            audit=_choice(issue.get("audit_status"), ("keep", "narrow", "refuted", "uncertain", "duplicate")),
            answer=_choice(issue.get("answer_status"), ("answered", "partial", "uncertain", "open")),
            evidence_position=("later" if a > n else "earlier" if a < n else "same")
            if type(n) is int and type(a) is int else "unknown")
    return data

