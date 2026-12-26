"""Import one external report into a new version, with local per-version PDF evidence."""

from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, StrictBool

from . import exports, external_location, external_parse, workflow


class ImportReview(BaseModel):
    file_id: str | None = Field(default=None, min_length=1, max_length=100)
    report: dict
    source_label: str = Field(default="", max_length=80)


class PreviewReview(BaseModel):
    file_id: str | None = Field(default=None, min_length=1, max_length=100)
    text: str = Field(default="", max_length=external_parse.MAX_TEXT)
    report: dict | None = None
    use_ai: StrictBool = False
    allow_ai: StrictBool = False
    allow_remote: StrictBool = False
    target: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


def _document(desk, manuscript_id, file_id):
    manuscript = desk.library.get_manuscript(manuscript_id)
    if file_id:
        file = next((f for f in manuscript["files"] if f["id"] == file_id), None)
        if not file or file["kind"] != "pdf" or not file["page_count"]:
            raise ValueError("请选择当前稿件中可阅读的 PDF，或选择暂不关联 PDF。")
        return manuscript, file
    return manuscript, None


def _locate(desk, document, report):
    issues = desk.pdf_call(external_location.locate, desk.library, document["id"] if document else None,
                           report["issues"])
    report["issues"] = issues
    if document:
        # Overview references come from the report, not verified verbatim quotes.
        for section in report["overview"]:
            pages = [n for n in section["pages"] if n <= document["page_count"]]
            if len(pages) < len(section["pages"]):
                report["warnings"].append("整体评审中的越界页码已移除，请核对所选 PDF。")
                section["pages"] = pages
    return report


def _draft(manuscript, report, source):
    """Preserve every imported point in the editable report. Only matched items are preselected."""
    issues = report["issues"]
    langs = [lang for lang in ("zh", "en") if (
        report[f"summary_{lang}"] or report[f"decision_reason_{lang}"]
        or any(section[lang] for section in report["overview"])
        or any(row[f"comment_{lang}"] or row[f"request_{lang}"] for row in issues)
    )]
    display = langs[0] if len(langs) == 1 else "bilingual"
    language = {"zh": "简体中文", "en": "English", "bilingual": "中英双语"}[display]
    for row in issues:
        row.update(comment=row["comment_zh"] or row["comment_en"], request=row["request_zh"] or row["request_en"],
                   source="ai", external=True, recommended=False, verification=row["location_status"])
    selected = [f"ai:{i}" for i, row in enumerate(issues) if row["verified"] and not row["manual_check"]]
    label = " ".join(source.replace("\x00", "").split())
    report.update(external_review=True, source_label=label, language=language, display_language=display,
                  template="zh" if display == "zh" else "journal",
                  summary=report["summary_zh"] or report["summary_en"], selected_keys=selected,
                  include_overview=bool(report["overview"]), include_requests=any(i["request"] for i in issues),
                  major_comments=[i for i in issues if i["severity"] in {"critical", "major"}],
                  minor_comments=[i for i in issues if i["severity"] not in {"critical", "major"}],
                  coverage={"external_review": True, "verified_issues": sum(i["verified"] for i in issues),
                            "pdf_located_issues": sum(i["pdf_located"] for i in issues)})
    report["markdown"] = workflow.render_review(report, manuscript, display_language=display,
                                                 include_requests=report["include_requests"])
    return report


def register_routes(app, desk):
    @app.get("/api/external-review/prompt")
    def external_prompt(genre: Literal["research", "review", "systematic"] = "research",
                        language: Literal["zh", "en", "bilingual"] = "bilingual"):
        return {"prompt": external_parse.prompt_template(genre, language)}

    @app.post("/api/manuscripts/{manuscript_id}/external-review/preview")
    def preview_external_review(manuscript_id: str, form: PreviewReview):
        _, file = _document(desk, manuscript_id, form.file_id)
        if form.report is not None:
            if form.text or form.use_ai:
                raise ValueError("重新核对时仅提交编辑后的结构化报告。")
            structured = external_parse.validate_report(form.report)
        else:
            client = None
            if form.use_ai:
                if not form.target:
                    raise HTTPException(409, "请重新确认用于识别的模型。")
                settings = desk.authorized_model(form.allow_ai, form.allow_remote, form.target)
                client = workflow.ChatClient(settings, form.allow_remote)
            structured = external_parse.parse_report(form.text, client=client)
        return {"file_id": form.file_id, "report": _locate(desk, file, structured)}

    @app.post("/api/manuscripts/{manuscript_id}/external-review", status_code=201)
    def save_external_review(manuscript_id: str, form: ImportReview):
        manuscript, file = _document(desk, manuscript_id, form.file_id)
        # Rebuild all evidence locally. No preview flag, coordinates or user-supplied markdown are trusted.
        clean = external_parse.validate_report(form.report)
        report = _draft(manuscript, _locate(desk, file, clean), form.source_label)
        model = "外部报告" + (" · " + report["source_label"] if report["source_label"] else "")
        return desk.state.add_artifact(manuscript_id, form.file_id, "review", report["language"], report, model)

    @app.get("/api/artifacts/{artifact_id}/annotated.pdf")
    def export_external_pdf(artifact_id: str):
        artifact, _, view = desk.review_context(artifact_id)
        if not artifact["data"].get("external_review") or not artifact["file_id"]:
            raise ValueError("请选择已关联 PDF 的外部审稿版本。")
        _, file = _document(desk, artifact["manuscript_id"], artifact["file_id"])
        marks = []
        for issue in view["issues"]:
            if (not issue.get("external") or not issue.get("verified") or not issue.get("rects")
                    or issue.get("decision") == "rejected"):
                continue
            note = "\n\n".join(dict.fromkeys(issue[k] for k in
                                 ("comment_zh", "comment_en", "request_zh", "request_en") if issue.get(k)))
            marks.append({**issue, "comment": note})
        if not marks:
            raise ValueError("此版本没有可导出的原文高亮。请先核对引句和采纳状态。")
        pdf = desk.pdf_call(desk.library.annotated_pdf, file["id"], marks)
        name = Path(file["name"]).stem + "-外部意见-" + artifact_id[:8] + ".pdf"
        return Response(pdf, media_type="application/pdf",
                        headers={"Content-Disposition": exports.content_disposition(name)})
