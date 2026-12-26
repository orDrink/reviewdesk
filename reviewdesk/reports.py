"""Build a short, selectable review from model evidence and reviewer notes."""

import re

from . import workflow


MAJOR = {"major", "critical"}
MINOR_FORMAT = re.compile(r"language|format|typo|writing|style|grammar|readability|格式|文字|语言|拼写|语法|排版", re.I)
BILINGUAL_FIELDS = ("comment_zh", "comment_en", "request_zh", "request_en")


def _localized(item: dict, field: str, *, chinese: bool) -> dict:
    original = str(item.get(field) or "").strip()
    zh, en = (str(item.get(f"{field}_{lang}") or "").strip() for lang in ("zh", "en"))
    if not zh and not en and original:
        if chinese:
            zh = original
        else:
            en = original
    return {field: original or en or zh, f"{field}_zh": zh, f"{field}_en": en}


def _candidate(key: str, item: dict, source: str, language: str, overrides: dict) -> dict:
    chinese = (bool(re.search(r"[\u3400-\u9fff]", str(item.get("comment") or ""))) if source == "manual" else
               bool(re.search(r"中文|汉语|chinese", language, re.I)))
    localized = {**_localized(item, "comment", chinese=chinese), **_localized(item, "request", chinese=chinese)}
    override = overrides.get(key, {})
    if override.get("original") == localized["comment"]:
        localized.update({field: override[field] for field in BILINGUAL_FIELDS if override.get(field)})
        if override.get("revised"):
            localized.update(revised=True, request="", request_zh="", request_en="")
    return {**item, **localized, "key": key, "source": source,
            "severity": item.get("severity") or "minor", "verified": item.get("verified", True)}


def _raw_issues(data: dict) -> list:
    if isinstance(data.get("issues"), list):
        return data["issues"]
    raw = []
    for group, severity in (("major_comments", "major"), ("minor_comments", "minor")):
        entries = data.get(group) or []
        for item in entries if isinstance(entries, list) else [entries]:
            raw.append(item if isinstance(item, dict) else {"comment": item, "severity": severity})
    return raw


def candidate_review(artifact: dict, manuscript: dict) -> dict:
    if artifact["kind"] != "review":
        raise ValueError("请选择审稿意见成果。")
    data = artifact["data"]
    language = data.get("language") or artifact["language"]
    overrides = data.get("candidate_overrides") or {}
    found, keys, excluded = [], set(), []
    decisions = data.get("decisions") or {}
    opposition = (data.get("coverage") or {}).get("opposition") or {}
    conflicts = {f'ai:{r["index"]}': r.get("reason_zh") or "请对照原稿核实"
                 for r in opposition.get("records", []) if isinstance(r, dict)
                 and type(r.get("index")) is int and r.get("outcome") == "conflict"}

    def add(key, item, source):
        if key in keys:
            return
        entry = _candidate(key, item, source, language, overrides)
        if not entry["comment"]:
            return
        entry["decision"] = decisions.get(key, "pending")
        if key in conflicts and not entry.get("opposition_hold"):
            entry["opposition_conflict"] = True
            entry["manual_check"] = entry.get("manual_check") or "反方指出潜在冲突 · " + str(conflicts[key])
        unsafe = not entry["verified"] or bool(entry.get("contradicted"))
        entry["requires_check"] = unsafe or bool(entry.get("manual_check") or entry.get("editor_hold"))
        if unsafe and entry["decision"] != "accepted":
            excluded.append(entry)
            return
        keys.add(key)
        found.append(entry)

    for note in manuscript["annotations"]:
        if note["source"] == "manual" and (not artifact["file_id"] or note["file_id"] == artifact["file_id"]):
            add(f"manual:{note['id']}", note, "manual")
    for index, item in enumerate(_raw_issues(data)):
        if isinstance(item, dict):
            source = "manual" if item.get("source") == "manual" else "ai"
            key = f"manual:{item['id']}" if source == "manual" and item.get("id") else f"ai:{index}"
            add(key, item, source)

    recommended = [item["key"] for item in sorted(found, key=lambda item: item.get("recommendation_rank", float("inf")))
                   if item.get("recommended") is True]
    if (not recommended and not (data.get("coverage") or {}).get("review_depth")
            and not any("recommended" in item for item in found if item["source"] == "ai")):
        cores = [item["key"] for item in found if item["severity"] in MAJOR][:7]
        small = [item["key"] for item in found if item["severity"] not in MAJOR
                 and MINOR_FORMAT.search(str(item.get("category", "")))][:3]
        recommended = cores + small
    selection = data.get("selected_keys", [key for key in recommended if key not in conflicts])
    selected = [key for key in selection if key in keys and decisions.get(key) != "rejected"]
    selected.extend(k for k, value in decisions.items() if value == "accepted" and k in keys and k not in selected)
    # The list's order depends only on immutable model rank and source order.
    found.sort(key=lambda issue: issue.get("recommendation_rank", float("inf")))
    for item in found:
        item["recommended"] = item["key"] in recommended

    return {"issues": found, "selected": selected, "excluded": excluded,
            "external_review": bool(data.get("external_review")),
            "include_overview": bool(data.get("include_overview")), "overview": data.get("overview", []),
            "display_language": data.get("display_language", "bilingual"),
            "include_requests": bool(data.get("include_requests")),
            "recommendation": data.get("recommendation") or "undecided",
            "decision_reason_zh": data.get("decision_reason_zh", ""), "decision_reason_en": data.get("decision_reason_en", ""),
            **_localized(data, "summary", chinese=bool(re.search(r"中文|汉语|chinese", language, re.I)))}


def selected_issues(view: dict, keys: list[str]) -> list[dict]:
    index = {item["key"]: item for item in view["issues"]}
    if any(key not in index for key in keys):
        raise ValueError("部分审稿意见已变更，请刷新候选列表。")
    return [index[key] for key in dict.fromkeys(keys)]


def compose(artifact: dict, manuscript: dict, view: dict, *, selected: list[str], display_language: str,
            include_requests: bool, summary_zh: str, summary_en: str, recommendation: str,
            include_overview: bool = False) -> dict:
    chosen = selected_issues(view, selected)
    report = {**artifact["data"], "source_artifact_id": artifact["id"], "edited": False,
              "selected_keys": [item["key"] for item in chosen], "display_language": display_language,
              "include_overview": include_overview,
              "decisions": {k: v for k, v in (artifact["data"].get("decisions") or {}).items()
                            if (v == "accepted") == (k in selected)},
              "include_requests": include_requests, "summary_zh": summary_zh.strip(), "summary_en": summary_en.strip(),
              "summary": (summary_zh if display_language == "zh" else summary_en or summary_zh).strip(),
              "recommendation": recommendation,
              "major_comments": [item for item in chosen if item["severity"] in MAJOR],
              "minor_comments": [item for item in chosen if item["severity"] not in MAJOR]}
    report["issues"] = _raw_issues(artifact["data"])
    if recommendation != view["recommendation"]:
        for key in ("decision_reason", "decision_reason_zh", "decision_reason_en"):
            report.pop(key, None)
    report["markdown"] = workflow.render_review(report, manuscript, display_language=display_language,
                                                 include_requests=include_requests)
    return report
