"""Local single-user HTTP API and background workflow runner."""

import json
import logging
import os
import re
import sqlite3
from collections import OrderedDict
from copy import deepcopy
from time import monotonic
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, nullcontext
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from threading import Event, RLock
from tempfile import TemporaryDirectory
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool, StrictInt
from starlette.background import BackgroundTask

from . import __version__, diagnostics, exports, local_ocr, pdf_reading, reports, review_followup, revision_review, translation, workflow
from .backup import BackupError
from .external_review import register_routes as register_external_review
from .inbox import InboxChanged, PdfInbox
from .mail_source import extract_review_links
from .mail_subscription import MailSubscription
from .ocr_install import OCRManager
from .state import ReportChanged, WorkflowState
from .storage import MAX_PDF_RENDER_WIDTH, FinalReviewChanged, Storage
from .revisions import ROLES
from .storage_imports import UploadInput, pasted_notification
from .updates import UpdateManager
from .workspace import Workspace, WorkspaceBusy, WorkspaceUnavailable


LOG = logging.getLogger(__name__)
WEB = Path(__file__).with_name("web")
DEFAULT_DATA_DIR = WEB.parent.parent / "data"
DEFAULTS = {"provider": "deepseek", "base_url": workflow.DEEPSEEK_BASE_URL,
            "model": workflow.DEEPSEEK_DEFAULT_MODEL, "api_key_env": workflow.DEEPSEEK_ENV, "timeout": 180}
MAX_UPLOAD = 150 * 1024 ** 2
HOSTS = {"127.0.0.1", "localhost", "::1"}
LANGUAGES = re.compile(r"^[\w .()（）\-]{1,40}$")
WORKSPACE_SWITCH_ROUTES = {"/api/workspace/location", "/api/workspace/import", "/api/workspace/cancel"}


class ReadingPage(BaseModel):
    page: StrictInt = Field(ge=1)


class FindText(BaseModel):
    query: str = Field(min_length=1, max_length=160)
    page: StrictInt | None = Field(default=None, ge=1)


class JobRequest(BaseModel):
    article_type: Literal["auto", "research", "review", "systematic"] = "auto"
    file_id: str = Field(min_length=1, max_length=100)
    mode: Literal["review", "translate", "full"]
    language: str = Field(default="简体中文", pattern=LANGUAGES.pattern, max_length=40)
    review_language: str | None = Field(default=None, pattern=LANGUAGES.pattern, max_length=40)
    review_depth: Literal["quick", "standard", "deep"] = "quick"
    literature_search: StrictBool = False
    literature_fulltext: StrictBool = False
    literature_until: str = Field(default="", max_length=10)
    literature_keywords: str = Field(default="", max_length=128)
    review_engine: Literal["configured", "codex", "hybrid"] = "configured"
    cli_timeout: int = Field(default=480, ge=5, le=600)
    translation_scope: Literal["front_matter", "full"] = "front_matter"
    template: Literal["journal", "short", "zh"] = "journal"
    compare_previous: StrictBool = False
    local_ocr: StrictBool = False
    page_vision: StrictBool = False
    context_file_ids: list[str] = Field(default_factory=list, max_length=8)
    allow_ai: StrictBool = False
    allow_remote: StrictBool = False


class ReportRequest(BaseModel):
    template: Literal["journal", "short", "zh"] = "journal"
    language: str = Field(default="English", pattern=LANGUAGES.pattern, max_length=40)
    include_annotations: StrictBool = False


class ReportEdit(BaseModel):
    markdown: str = Field(min_length=1, max_length=1_000_000)
    expected_markdown: str | None = Field(default=None, max_length=1_000_000)
    as_copy: StrictBool = False
    recovery_session: str = Field(default="", pattern=r"^[0-9a-f]{32}$")
    recovery_token: str = Field(default="", pattern=r"^[0-9a-f]{32}$")


class RecoveryEdit(BaseModel):
    session_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    markdown: str | None = Field(max_length=1_000_000)


class CompleteReviewRequest(BaseModel):
    artifact_id: str | None = Field(default=None, min_length=1, max_length=100)
    markdown: str | None = Field(default=None, max_length=1_000_000)
    previous_final_artifact_id: str | None = Field(default=None, min_length=1, max_length=100)


class CandidateVote(BaseModel):
    key: str = Field(pattern=r"^ai:[0-9]{1,7}$")
    decision: Literal["accepted", "rejected", "pending"]
    confirmed: StrictBool = False


class ReportComposition(BaseModel):
    include_overview: StrictBool = False
    selected: list[str] = Field(default_factory=list, max_length=100)
    display_language: Literal["bilingual", "zh", "en"] = "bilingual"
    include_requests: StrictBool = False
    summary_zh: str = Field(default="", max_length=8000)
    summary_en: str = Field(default="", max_length=8000)
    recommendation: Literal["accept", "minor_revision", "major_revision", "reject", "undecided"] = "undecided"


class BilingualRequest(BaseModel):
    selected: list[str] = Field(default_factory=list, max_length=100)
    allow_ai: StrictBool = False
    allow_remote: StrictBool = False


class SelectionTranslation(BaseModel):
    page: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=2000)
    language: str = Field(default="简体中文", pattern=LANGUAGES.pattern, max_length=40)
    target: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    allow_ai: StrictBool = False
    allow_remote: StrictBool = False


class DialogueMessage(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=4500)


class DialogueRequest(BaseModel):
    article_type: Literal["auto", "research", "review", "systematic"] = "auto"
    reading: Literal["full", "focused"] = "full"
    question: str = Field(min_length=1, max_length=1800)
    history: list[DialogueMessage] = Field(default_factory=list, max_length=6)
    artifact_id: str = Field(default="", max_length=100)
    key: str = Field(default="", max_length=130)
    review_keys: list[str] = Field(default_factory=list, max_length=32)
    selection: str = Field(default="", max_length=3500)
    engine: Literal["configured", "codex"] = "configured"
    target: str = Field(pattern=r"^[0-9a-f]{64}$")
    allow_ai: StrictBool = False
    allow_remote: StrictBool = False


class CandidateRevision(BaseModel):
    key: str = Field(min_length=1, max_length=130)
    previous_zh: str
    previous_en: str
    zh: str = Field(min_length=1, max_length=1600)
    en: str = Field(min_length=1, max_length=1600)


class RemoteConsent(BaseModel):
    allow_remote: StrictBool = False


class InboxSettings(BaseModel):
    path: str = Field(default="", max_length=2048)


class ManuscriptMetadataSource(BaseModel):
    file_id: str | None = Field(default=None, min_length=1, max_length=100)


class WorkspaceLocation(BaseModel):
    path: str = Field(min_length=1, max_length=2048)
    action: Literal["copy", "open", "create"]


class Preferences(BaseModel):
    landing: Literal["overview", "library", "deadlines"] | None = None
    pdf_zoom: StrictInt | None = Field(default=None, ge=40, le=220, multiple_of=20)
    show_status_bar: StrictBool | None = None
    theme: Literal["navy", "teal", "plum", "amber"] | None = None
    appearance: Literal["system", "light", "dark"] | None = None
    check_updates_on_start: StrictBool | None = None
    download_updates_automatically: StrictBool | None = None


class Interrupted(Exception):
    pass


def selection_target(settings: dict) -> str:
    parts = [settings[key] for key in ("provider", "base_url", "model")]
    return sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


class Desk:
    def __init__(self, data_dir: Path, inbox_dir: Path | None = None, *, profile=None):
        self.ocr = OCRManager(profile)
        self.read_cache = OrderedDict()
        self.library = Storage(data_dir)
        self.state = WorkflowState(data_dir)
        self.mail = MailSubscription(self.state, self.library, self.pdf_call)
        inbox_parent = data_dir.parent if data_dir == DEFAULT_DATA_DIR.resolve() else data_dir
        self.inbox = PdfInbox(self.state, inbox_dir or inbox_parent / "待导入PDF")
        self.lock = RLock()
        self.key = ""
        self.events: dict[str, Event] = {}
        self.pending: dict[str, object] = {}
        self.executor: ThreadPoolExecutor | None = None
        self.pdf_executor: ThreadPoolExecutor | None = None

    def pdf_call(self, operation, *args, **kwargs):
        # Keep MuPDF calls on one thread, including the initial import extraction.
        return self.pdf_executor.submit(operation, *args, **kwargs).result()

    def settings(self) -> dict:
        with self.lock:
            return {**DEFAULTS, **self.state.settings(), "api_key": self.key}

    def save_settings(self, changes: dict) -> dict:
        with self.lock:
            previous = self.settings()
            sanitized = {key: changes[key] for key in (*DEFAULTS, "api_key") if key in changes}
            merged = {**previous, **sanitized}
            if "provider" in changes and changes["provider"] != previous["provider"]:
                if "base_url" not in changes:
                    merged["base_url"] = ""
                if "model" not in changes:
                    merged["model"] = ""
            if not merged.get("api_key") and not changes.get("clear_api_key"):
                merged["api_key"] = previous["api_key"]
            endpoint_changed = (merged.get("provider"), merged.get("base_url")) != (previous["provider"], previous["base_url"])
            if changes.get("clear_api_key") or (endpoint_changed and not changes.get("api_key")):
                merged["api_key"] = ""
            if endpoint_changed and "api_key_env" not in changes:
                merged["api_key_env"] = ""
            settings = workflow.validate_settings(merged)
            self.state.save_settings({key: settings.get(key, fallback) for key, fallback in DEFAULTS.items()})
            self.key = settings.get("api_key", "")
            return workflow.public_settings(self.settings())

    def detail(self, manuscript_id: str) -> dict:
        return {**self.library.get_manuscript(manuscript_id),
                "artifacts": self.state.artifacts(manuscript_id), "jobs": self.state.jobs(manuscript_id)}

    def artifact(self, artifact_id: str) -> dict:
        try:
            return self.state.artifact(artifact_id)
        except KeyError:
            return self.library.final_review_artifact(artifact_id)

    def review_context(self, artifact_id: str):
        artifact = self.state.artifact(artifact_id)
        manuscript = self.library.get_manuscript(artifact["manuscript_id"])
        return artifact, manuscript, reports.candidate_review(artifact, manuscript)

    def authorized_model(self, allow_ai: bool, allow_remote: bool, target: str | None = None) -> dict:
        if not allow_ai:
            raise HTTPException(403, "请先确认期刊政策允许本次模型处理。")
        settings = workflow.validate_settings(self.settings())
        if target is not None and target != selection_target(settings):
            raise HTTPException(409, "划词翻译的模型设置已更改，请重新确认。")
        if settings["is_remote"] and not allow_remote:
            raise HTTPException(403, "请确认本次选中的文字可以发送给所选模型。")
        return settings

    def analyze_notice(self, text: str, requested: bool, allow_remote: bool) -> tuple[dict, dict]:
        if not requested or not text.strip():
            return {}, {"status": "skipped", "message": ""}
        settings = workflow.validate_settings(self.settings())
        if not settings.get("model") or not settings.get("base_url"):
            return {}, {"status": "unavailable", "message": "还没有可用的模型配置，已按本地规则识别通知。"}
        if settings["is_remote"] and not allow_remote:
            raise HTTPException(403, "请使用 AI 导入按钮确认本次将通知文本发送给所选模型。")
        try:
            model_settings = {**settings, "timeout": min(settings["timeout"], 45)}
            fields = workflow.analyze_notification(text, model_settings, allow_remote=allow_remote)
        except workflow.WorkflowError as error:
            return {}, {"status": "failed", "message": f"AI 识别未完成，已按本地规则导入。{error}"}
        message = (f"AI 已核对 {len(fields)} 项通知信息，请核对日期和要求。" if fields else
                   "AI 未找到可核对的信息，已按本地规则识别通知。")
        return fields, {"status": "completed", "message": message}

    def start_job(self, manuscript_id: str, form: JobRequest) -> dict:
        if not form.allow_ai:
            raise HTTPException(403, "请先确认该稿件的期刊政策允许本次模型处理。")
        with self.lock:
            record = self.library.get_file(form.file_id)
            if record["manuscript_id"] != manuscript_id:
                raise KeyError("找不到该稿件的附件")
            if record["kind"] not in {"pdf", "document"} or not record["page_count"]:
                raise ValueError("请选择有可提取正文的 PDF 或文档附件。")
            if form.compare_previous or form.context_file_ids:
                self.review_materials(record, form)
            if form.mode == "translate" and form.review_engine != "configured":
                raise ValueError("仅翻译任务请直接选择已配置的服务。")
            settings = workflow.engine_settings(self.settings(), form.review_engine)
            settings["cli_timeout"] = form.cli_timeout
            if form.literature_fulltext and not form.literature_search:
                raise ValueError("请先允许本次文献检索。")
            if form.literature_search:
                if (form.mode == "translate" or form.review_depth == "quick" or not form.allow_remote
                        or not (settings["provider"] == "codex" or workflow.official_deepseek(
                            settings["provider"], settings["base_url"]))):
                    raise ValueError("文献检索需要授权联网并选择官方 DeepSeek 或 Codex 的标准、深度审稿。")
                workflow.literature.options(form.literature_until, form.literature_keywords)
            if form.page_vision and (record["kind"] != "pdf" or form.mode == "translate" or not form.allow_remote
                                     or not workflow.supports_page_vision(settings)):
                raise ValueError("原页复核仅用于已授权的官方 deepseek-flash 主稿 PDF 审稿。")
            if not settings.get("model"):
                raise ValueError("请先在模型设置中填写模型名称。")
            if workflow.public_settings(settings).get("is_remote") and not form.allow_remote:
                raise HTTPException(403, "需要明确授权将本次任务所选的稿件及附件正文发送给模型服务。")
            workflow.ChatClient(settings, form.allow_remote)
            try:
                name = settings["model"] + (" + Codex CLI" if form.review_engine == "hybrid" else "")
                job = self.state.create_job(manuscript_id, form.file_id, form.mode, name)
            except sqlite3.IntegrityError as error:
                raise HTTPException(409, "这篇稿件已有任务在运行或排队。") from error
            event = Event()
            self.events[job["id"]] = event
            try:
                self.pending[job["id"]] = self.executor.submit(self.run_job, job, form, settings, event)
            except RuntimeError as error:
                self.events.pop(job["id"], None)
                self.state.update_job(job["id"], "failed", 0, "任务未启动", "审稿台正在关闭，重新打开后可重试。")
                raise HTTPException(503, "审稿台正在关闭，重新打开后可重试。") from error
        return job

    def cancel_job(self, job_id: str) -> dict:
        with self.lock:
            job = self.state.job(job_id)
            event = self.events.get(job_id)
            if event and job["state"] in {"queued", "running"}:
                event.set()
                pending = self.pending.get(job_id)
                if pending and pending.cancel():
                    self.events.pop(job_id, None)
                    self.pending.pop(job_id, None)
                    self.state.update_job(job_id, "cancelled", job["progress"], "任务已取消")
                else:
                    self.state.update_job(job_id, "running", job["progress"], "正在取消，等待当前步骤退出")
            return self.state.job(job_id)

    def review_materials(self, file: dict, form: JobRequest):
        if form.mode == "translate":
            raise ValueError("旧稿和补充材料仅用于审稿任务。")
        previous = self.library.get_previous_revision(file["id"]) if form.compare_previous else None
        if form.compare_previous and (previous is None or file["kind"] != "pdf" or previous["kind"] != "pdf"
                                      or previous["manuscript_id"] != file["manuscript_id"]):
            raise ValueError("该稿件没有可比较的上一版 PDF。请先在材料中确认版本关系。")
        supporting = []
        for file_id in dict.fromkeys(form.context_file_ids):
            item = self.library.get_file(file_id)
            if (item["manuscript_id"] != file["manuscript_id"] or item["id"] == file["id"]
                    or item.get("role") not in {"supplement", "attachment"}
                    or item["kind"] not in {"pdf", "document"} or not item["page_count"]):
                raise ValueError("请选择当前稿件内带有可读文本的补充材料或附件。")
            supporting.append(item)
        return previous, supporting

    def review_source(self, file, check_cancelled, use_ocr=False, progress=None):
        if file["kind"] == "pdf":
            check_cancelled()
            path = self.library.file_path(file)
            stat = path.stat()
            interpreter = local_ocr.interpreter(self.ocr.profile) if use_ocr and self.ocr.status()["available"] else None
            key = (file["id"], file.get("sha256"), stat.st_size, stat.st_mtime_ns, use_ocr, interpreter)
            with self.lock:
                if key in self.read_cache:
                    self.read_cache.move_to_end(key)
                    pages, coverage = deepcopy(self.read_cache[key])
                    coverage["read_cache_hit"] = True
                    return pages, coverage
            regions = {} if use_ocr else None
            pages, coverage = self.pdf_call(pdf_reading.read_pdf, path, check_cancelled, regions=regions)
            if regions and interpreter:
                local_ocr.enhance(pages, coverage, regions,
                                  lambda n, rect: self.pdf_call(pdf_reading.render_region, path, n, rect),
                                  check_cancelled, progress, profile=self.ocr.profile)
            elif regions:
                coverage["ocr_unavailable"] = True
            check_cancelled()
            if not coverage.get("ocr_failed_pages") and not coverage.get("ocr_unavailable"):
                # A bounded, process-only cache of parsed text. Reviews and credentials never enter it.
                with self.lock:
                    self.read_cache[key] = deepcopy((pages, coverage))
                    while len(self.read_cache) > 5 or sum(
                            data[1].get("extracted_chars", 0) for data in self.read_cache.values()) > 3_000_000:
                        self.read_cache.popitem(last=False)
            return pages, coverage
        return self.library.get_pages(file["id"]), {}

    def revision_material_context(self, file, pages, extraction, manuscript, form, check_cancelled):
        previous, supporting = self.review_materials(file, form)
        comparison = None
        if previous:
            prior_pages, prior_coverage = self.review_source(previous, check_cancelled, form.local_ocr)
            comparison = revision_review.compare_versions(prior_pages, pages)
            comparison.update(previous_file=previous["name"], current_file=file["name"],
                              previous_text_pages=sum(bool(page["text"]) for page in prior_pages),
                              previous_total_pages=prior_coverage["total_pages"])
            comparison["limited"] |= (
                comparison["previous_text_pages"] < comparison["previous_total_pages"]
                or any(not page["text"] for page in pages)
                or bool(extraction.get("truncated_pages") or extraction.get("unindexed_pages")
                        or prior_coverage["truncated_pages"] or prior_coverage.get("ocr_failed_pages")
                        or extraction.get("ocr_failed_pages") or prior_coverage.get("ocr_pages")
                        or extraction.get("ocr_pages"))
            )
        extras = []
        for item in supporting:
            extra_pages, extra_coverage = self.review_source(item, check_cancelled, form.local_ocr)
            extras.append({"name": item["name"], "pages": extra_pages,
                           "total_pages": extra_coverage.get("total_pages", item["page_count"]),
                           "truncated": bool(extra_coverage.get("truncated_pages") or extra_coverage.get("ocr_failed_pages")
                                             or extra_coverage.get("ocr_pages"))})
        return comparison, extras

    def run_job(self, job: dict, form: JobRequest, settings: dict, event: Event):
        job_id, manuscript_id, file_id = job["id"], job["manuscript_id"], job["file_id"]
        fraction = 0.0

        def check_cancelled():
            if event.is_set():
                raise Interrupted

        def progress(value: float, message: str):
            nonlocal fraction
            check_cancelled()
            fraction = max(fraction, min(0.97, value))
            self.state.update_job(job_id, "running", fraction, message)

        try:
            read_start = monotonic()
            progress(0.01, "正在读取稿件正文")
            file = self.library.get_file(file_id)
            manuscript = self.library.get_manuscript(manuscript_id)
            pages, extraction = self.review_source(file, check_cancelled, form.local_ocr,
                                                 lambda message: progress(.02, message))
            extraction["read_seconds"] = round(monotonic() - read_start, 3)
            metadata = {key: manuscript.get(key, "") for key in ("title", "journal", "manuscript_number", "doi")}
            translating = form.mode in {"translate", "full"}
            translated_front = None
            model_start = monotonic()
            usage = workflow.review_stages.Usage() if translating else None
            if translating:
                progress(0.03, "正在提取并翻译题目、关键词和摘要")
                hints = {**metadata, "abstract": manuscript.get("abstract", ""), "keywords": manuscript.get("keywords", "")}
                if manuscript.get("metadata_sources", {}).get("title", "").startswith("文件名"):
                    hints["title"] = ""
                translated_front = translation.front_matter(
                    pages, hints, form.language, settings, form.allow_remote, check_cancelled=check_cancelled, usage=usage
                )
            run_main = form.mode in {"review", "full"} or form.translation_scope == "full"
            if run_main:
                mode = "review" if form.mode == "full" and form.translation_scope == "front_matter" else form.mode
                context = {"usage": usage} if translating else {}
                if form.local_ocr and file["kind"] == "pdf" and form.mode != "translate":
                    pdf_path = self.library.file_path(file)
                    context["figure_reader"] = lambda numbers: workflow.review_evidence.read_figures(
                        numbers, lambda n: self.pdf_call(pdf_reading.figure_tiles, pdf_path, n),
                        self.ocr.profile, check_cancelled)
                if form.page_vision:
                    progress(.14, "准备本次授权的主稿页图")
                    path = self.library.file_path(file)
                    context["image_renderer"] = lambda n: self.pdf_call(pdf_reading.render_region, path, n, ())
                if form.compare_previous or form.context_file_ids:
                    progress(0.14, "正在对照上一版或读取补充材料")
                    comparison, supporting = self.revision_material_context(file, pages, extraction, manuscript, form, check_cancelled)
                    context.update(comparison=comparison, supporting=supporting)
                output = workflow.run_workflow(mode=mode, pages=pages, settings=settings, metadata=metadata,
                                               literature_search=form.literature_search,
                                               literature_fulltext=form.literature_fulltext,
                                               literature_until=form.literature_until,
                                               literature_keywords=form.literature_keywords,
                                               language=form.language, review_language=form.review_language,
                                               review_depth=form.review_depth, article_type=form.article_type,
                                               template=form.template, allow_remote=form.allow_remote,
                                               progress=(lambda value, message: progress(0.15 + 0.8 * value, message)) if translating else progress,
                                               check_cancelled=check_cancelled, extraction=extraction, **context)
            else:
                output = {"coverage": {**extraction, "total_pages": len(pages), "text_pages": sum(bool(page["text"]) for page in pages),
                                       "translated_pages": 0, "missing_pages": []}}
            progress(0.97, "正在核对原文位置并保存成果")
            marks = []
            coverage = output.setdefault("coverage", {})
            if usage is not None:
                coverage.update(api_usage=usage.summary(), workflow_seconds=round(monotonic() - model_start, 2))
            physical_pages = extraction.get("total_pages", max(file["page_count"], len(pages)))
            coverage["total_pages"] = physical_pages
            if physical_pages > len(pages):
                coverage["unindexed_pages"] = physical_pages - len(pages)
            if file["kind"] == "pdf":
                references = [r for issue in output.get("issues", []) for r in issue.get("linked_sources", [])]
                references.extend(r for check in coverage.get("method_checks", []) for r in check["anchors"])
                references.extend(r for check in coverage.get("design_review", {}).get("checks", [])
                                  for r in check["anchors"])
                references.extend(coverage.get("literature", {}).get("comparisons", []))
                references.extend(issue["priority_check"] for issue in output.get("issues", [])
                                  if issue.get("priority_check"))
                references.extend(est[k] for est in coverage.get("priority_review", {}).get("estimates", [])
                                  for k in ("a", "b"))
                references.extend(est[k] for est in coverage.get("formula_checks", []) for k in ("a", "b"))
                if references:
                    self.pdf_call(self.library.locate_candidates, file_id, references)
                    coverage["pdf_linked_locations"] = sum(bool(r.get("rects")) for r in references)
            for issue in output.get("issues", []):
                check_cancelled()
                if not issue.get("verified"):
                    continue
                rects = self.pdf_call(self.library.locate_quote, file_id, issue["page"], issue["quote"]) \
                    if file["kind"] == "pdf" and not issue.get("ocr_quote") else []
                if not rects and file["kind"] == "pdf" and not issue.get("ocr_quote"):
                    fragment, rects = self.pdf_call(self.library.locate_fragment, file_id,
                                                    issue["page"], issue["quote"])
                    if fragment and rects:
                        issue["located_fragment"] = fragment
                issue.update(pdf_located=bool(rects), rects=rects)
                if issue.get("recommended") is False:
                    continue
                if file["kind"] == "pdf":
                    marks.append({**issue, "file_id": file_id, "rects": rects, "source": "ai"})
            coverage["pdf_located_issues"] = sum(bool(mark["rects"]) for mark in marks)
            coverage["pdf_partial_locations"] = sum(bool(mark.get("located_fragment")) for mark in marks)
            outputs = []
            if translating:
                outputs.append(("translation", form.language, {"scope": form.translation_scope, "front_matter": translated_front,
                                                              "pages": output.get("translation", []), "coverage": coverage}))
            if "review" in output:
                outputs.append(("review", output["review"]["language"],
                                {**output["review"], "issues": output.get("issues", []), "coverage": coverage}))
            with self.lock:
                check_cancelled()
                inserted_marks = []
                finished = False
                try:
                    if marks:
                        inserted_marks = self.library.add_annotations(manuscript_id, marks, inserted_only=True)
                    missing_abstract = bool(translating and manuscript.get("abstract")
                                            and not translated_front.get("abstract", {}).get("translation"))
                    incomplete = missing_abstract or (run_main and bool(
                        coverage.get("missing_pages") or coverage.get("unindexed_pages") or coverage.get("truncated_pages")
                        or coverage.get("ocr_failed_pages") or coverage.get("formula_image_pages") or coverage.get("ocr_pages")
                        or coverage.get("low_text_pages") or coverage.get("unseen_figure_pages")
                        or coverage.get("attachment_link_pages") or coverage.get("legacy_math_pages")
                    ))
                    finished = self.state.finish_job(job, outputs, "已完成，部分内容需人工核读" if incomplete else "已完成")
                finally:
                    if inserted_marks and not finished:
                        self.library.delete_annotations(manuscript_id, [mark["id"] for mark in inserted_marks])
        except Interrupted:
            self.state.update_job(job_id, "cancelled", fraction, "任务已取消")
        except Exception as error:
            if event.is_set():
                self.state.update_job(job_id, "cancelled", fraction, "任务已取消")
            elif isinstance(error, (ValueError, KeyError)):
                self.state.update_job(job_id, "failed", fraction, "处理失败", str(error)[:1000])
            else:
                LOG.error("Workflow failed: %s", type(error).__name__)
                self.state.update_job(job_id, "failed", fraction, "处理失败", "文件读取、模型连接或保存时遇到异常。请检查模型配置和附件后重试。")
        finally:
            with self.lock:
                self.events.pop(job_id, None)
                self.pending.pop(job_id, None)

async def read_uploads(files: list[UploadFile], notification_text: str, inbox: PdfInbox,
                       inbox_selection: str) -> list[UploadInput]:
    if len(inbox_selection) > 100_000:
        raise ValueError("收件文件选择过多，请重新选择。")
    try:
        tokens = json.loads(inbox_selection)
    except json.JSONDecodeError as error:
        raise ValueError("收件文件选择无效，请刷新列表后重试。") from error
    if not isinstance(tokens, list) or any(not isinstance(token, str) or len(token) > 1600 for token in tokens):
        raise ValueError("收件文件选择无效，请刷新列表后重试。")
    uploads = [UploadInput("notice", *pasted_notification(notification_text))] if notification_text.strip() else []
    total = sum(len(upload.body) for upload in uploads)
    if len(files) + len(uploads) + len(tokens) > 60:
        raise HTTPException(413, "每次最多导入 60 个文件。")
    for index, file in enumerate(files):
        payload = await file.read(MAX_UPLOAD - total + 1)
        total += len(payload)
        if total > MAX_UPLOAD:
            raise HTTPException(413, "导入文件合计超过 150 MB。")
        if not payload:
            raise ValueError(f"不能添加空文件：{file.filename or '未命名'}")
        uploads.append(UploadInput(f"upload:{index}", file.filename or "untitled", payload))
    if tokens:
        sources = await run_in_threadpool(inbox.read, tokens, MAX_UPLOAD - total)
        uploads.extend(UploadInput("inbox:" + token, name, payload)
                       for token, (name, payload) in zip(dict.fromkeys(tokens), sources, strict=True))
    return uploads


def object_json(value: str) -> dict:
    result = json.loads(value)
    if not isinstance(result, dict):
        raise ValueError("稿件信息需要为 JSON 对象。")
    return result


def file_option_map(value, allowed):
    options = object_json(value)
    if len(options) > 100 or any(len(key) > 1700 or not isinstance(choice, str) or not allowed(choice)
                                 for key, choice in options.items()):
        raise ValueError("文件用途或对照版本选择无效，请重新选择。")
    return options


def workspace_operation(operation, *args):
    try:
        return operation(*args)
    except sqlite3.Error as error:
        raise BackupError("无法读取工作区数据库，请检查文件是否完整且当前未被其他程序占用。") from error
    except OSError as error:
        raise BackupError("无法访问所选目录或文件，请检查路径、权限和可用磁盘空间。") from error


def create_app(data_dir: Path | str | None = None, *, inbox_dir: Path | None = None,
               start_mail: bool = True, workspace_profile: Path | None = None,
               workspace_can_switch: bool = True, updater: UpdateManager | None = None) -> FastAPI:
    directory = Path(data_dir or os.environ.get("REVIEWDESK_DATA_DIR") or DEFAULT_DATA_DIR).resolve()
    desk = Desk(directory, inbox_dir, profile=workspace_profile)
    workspace = Workspace(desk, directory, workspace_profile, workspace_can_switch)
    desk.workspace = workspace

    @asynccontextmanager
    async def lifespan(_app):
        desk.state.recover_interrupted()
        desk.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reviewdesk")
        desk.pdf_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reviewdesk-pdf")
        if start_mail:
            desk.mail.start()
        try:
            if updater is not None:
                try:
                    preferences = workspace.preferences()
                    if preferences["check_updates_on_start"]:
                        updater.start_check(auto_download=preferences["download_updates_automatically"])
                except (OSError, ValueError):
                    LOG.warning("Could not start the application update check.")
            yield
        finally:
            desk.ocr.close()
            if updater is not None:
                updater.close()
            if start_mail:
                desk.mail.close()
            for job_id in list(desk.events):
                desk.cancel_job(job_id)
            desk.executor.shutdown(wait=False, cancel_futures=True)
            desk.pdf_executor.shutdown(wait=True, cancel_futures=False)

    app = FastAPI(title="ReviewDesk 审稿台", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.desk = desk
    app.state.workspace = workspace
    register_external_review(app, desk)

    @app.middleware("http")
    async def local_access(request: Request, call_next):
        try:
            host = urlsplit(f"//{request.headers.get('host', '')}").hostname
        except ValueError:
            host = None
        if host not in HOSTS:
            return JSONResponse({"detail": "该应用只接受本机访问。"}, 403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "跨站请求已阻止。"}, 403)
        writes = request.method not in {"GET", "HEAD", "OPTIONS"}
        route = request.url.path.rstrip("/")
        if writes:
            origin = request.headers.get("origin")
            if origin and origin != f"{request.url.scheme}://{request.headers['host']}":
                return JSONResponse({"detail": "跨来源请求已阻止。"}, 403)
            length = request.headers.get("content-length", "")
            if route != "/api/workspace/import" and length.isdecimal() and int(length) > MAX_UPLOAD + 1024 ** 2:
                return JSONResponse({"detail": "请求过大。"}, 413)
            if route in WORKSPACE_SWITCH_ROUTES and not workspace.can_switch:
                return JSONResponse({"detail": "当前启动方式的工作区由启动参数指定，请在启动时设置 --data-dir。"}, 403)
        try:
            with workspace.write_request() if writes and route not in WORKSPACE_SWITCH_ROUTES else nullcontext():
                response = await call_next(request)
        except WorkspaceBusy as error:
            response = JSONResponse({"detail": str(error)}, 409)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "base-uri 'none'; form-action 'self'; object-src 'none'; frame-src 'self' blob:"
        )
        return response

    @app.exception_handler(ValueError)
    async def bad_input(_request, error):
        return JSONResponse({"detail": str(error)[:1000]}, 400)

    @app.exception_handler(InboxChanged)
    async def stale_inbox(_request, error):
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(WorkspaceBusy)
    async def busy_workspace(_request, error):
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(WorkspaceUnavailable)
    async def static_workspace(_request, error):
        return JSONResponse({"detail": str(error)}, 403)

    @app.exception_handler(ReportChanged)
    @app.exception_handler(FinalReviewChanged)
    async def stale_review(_request, error):
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(KeyError)
    @app.exception_handler(FileNotFoundError)
    async def not_found(_request, error):
        return JSONResponse({"detail": str(error).strip("'")[:500] if isinstance(error, KeyError) else "找不到所选文件。"}, 404)

    @app.get("/")
    def home():
        return FileResponse(WEB / "index.html")

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": __version__}

    @app.get("/api/workspace")
    def workspace_status():
        return workspace_operation(workspace.status)

    @app.get("/api/workspace/export")
    def export_workspace():
        temporary = TemporaryDirectory(prefix="reviewdesk-export-")
        output = Path(temporary.name) / f"ReviewDesk-backup-{datetime.now():%Y%m%d-%H%M%S}.zip"
        try:
            workspace_operation(workspace.export, output)
        except BaseException:
            temporary.cleanup()
            raise
        return FileResponse(output, media_type="application/zip", filename=output.name,
                            background=BackgroundTask(temporary.cleanup))

    @app.post("/api/workspace/location")
    def change_workspace(form: WorkspaceLocation):
        return workspace_operation(workspace.change_location, form.path, form.action)

    @app.post("/api/workspace/import")
    def import_workspace(file: UploadFile = File(...), path: str = Form(..., min_length=1, max_length=2048)):
        # Starlette spools UploadFile to a private temporary file as it streams.
        return workspace_operation(workspace.import_backup, path, file.file)

    @app.post("/api/workspace/cancel")
    def cancel_workspace():
        return workspace_operation(workspace.cancel)

    @app.get("/api/preferences")
    def preferences():
        return workspace_operation(workspace.preferences)

    @app.put("/api/preferences")
    def save_preferences(form: Preferences):
        return workspace_operation(workspace.save_preferences, form.model_dump(exclude_none=True))

    @app.post("/api/formula-check")
    def formula_check(form: dict):
        from .formula_tool import solve
        try:
            return solve(*(form.get(k, "") for k in ("expression", "bindings", "unit", "reported")))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/ocr")
    def ocr_status():
        return desk.ocr.status()

    @app.post("/api/ocr/install", status_code=202)
    def install_ocr():
        return desk.ocr.start()

    @app.post("/api/ocr/check", status_code=202)
    def check_ocr():
        return desk.ocr.start(verify=True)

    @app.post("/api/ocr/cancel", status_code=202)
    def cancel_ocr():
        return desk.ocr.cancel()

    @app.get("/api/updates")
    def update_status():
        if updater is None:
            return {"enabled": False, "current_version": __version__, "latest_version": "", "state": "idle",
                    "downloaded_bytes": 0, "total_bytes": 0, "checked_at": "", "release_url": "",
                    "message": "应用内更新在 Windows 安装版中可用。"}
        return updater.status()

    @app.post("/api/updates/check", status_code=202)
    def check_for_updates():
        if updater is None:
            raise HTTPException(403, "应用内更新在 Windows 安装版中可用。")
        preferences = workspace_operation(workspace.preferences)
        return updater.start_check(auto_download=preferences["download_updates_automatically"])

    @app.post("/api/updates/download", status_code=202)
    def download_update():
        if updater is None:
            raise HTTPException(403, "应用内更新在 Windows 安装版中可用。")
        return updater.start_download()

    @app.get("/api/manuscripts")
    def manuscripts(q: str = Query(default="", max_length=500), status: str = Query(default="", max_length=30)):
        rows = desk.library.list_manuscripts(q, status)
        if rows:
            # One aggregate query, without fetching the reports or their prompts.
            with desk.state.connect() as db:
                activity = {r["manuscript_id"]: r for r in db.execute("""
                    SELECT a.manuscript_id, MAX(a.updated_at) AS latest, COUNT(r.token) AS copies
                    FROM artifacts a LEFT JOIN review_recovery r ON r.artifact_id = a.id
                    WHERE a.kind IN ('review', 'report') GROUP BY a.manuscript_id
                """)}
            for row in rows:
                summary = activity.get(row["id"])
                row["review_updated_at"] = summary["latest"] if summary else None
                row["recovery_count"] = summary["copies"] if summary else 0
        return rows

    @app.get("/api/inbox/settings")
    def inbox_settings():
        return desk.inbox.settings()

    @app.put("/api/inbox/settings")
    def save_inbox_settings(form: InboxSettings):
        return desk.inbox.configure(form.path)

    @app.get("/api/inbox/files")
    def inbox_files(q: str = Query(default="", max_length=255)):
        return desk.inbox.files(q)

    @app.get("/api/mail/settings")
    def mail_settings():
        return desk.mail.settings()

    @app.put("/api/mail/settings")
    def save_mail_settings(fields: dict):
        return desk.mail.configure(fields)

    @app.post("/api/mail/test")
    def test_mail():
        return desk.mail.test()

    @app.post("/api/mail/sync", status_code=202)
    def sync_mail():
        return desk.mail.sync()

    @app.post("/api/import/preview")
    async def preview_import(files: list[UploadFile] = File(default=[]), metadata: str = Form(default="{}"),
                             notification_text: str = Form(default=""), inbox_selection: str = Form(default="[]"),
                             attachment_roles: str = Form(default="{}", max_length=175_000),
                             manuscript_id: str = Form(default="", max_length=32)):
        uploads = await read_uploads(files, notification_text, desk.inbox, inbox_selection)
        roles = file_option_map(attachment_roles, (ROLES | {"auto"}).__contains__)
        return await run_in_threadpool(desk.pdf_call, desk.library.import_preview, object_json(metadata),
                                       uploads, roles, manuscript_id)

    @app.post("/api/manuscripts", status_code=201)
    async def add_manuscript(files: list[UploadFile] = File(default=[]), metadata: str = Form(default="{}"),
                             notification_text: str = Form(default=""), inbox_selection: str = Form(default="[]"),
                             attachment_roles: str = Form(default="{}", max_length=175_000),
                             confirmed_match_id: str = Form(default="", max_length=32),
                             previous_file_ids: str = Form(default="{}", max_length=175_000),
                             analyze_notification: bool = Form(default=False), allow_notification_remote: bool = Form(default=False)):
        uploads = await read_uploads(files, notification_text, desk.inbox, inbox_selection)
        fields = object_json(metadata)
        roles = file_option_map(attachment_roles, (ROLES | {"auto"}).__contains__)
        previous = file_option_map(previous_file_ids, lambda file_id: re.fullmatch(r"[0-9a-f]{32}", file_id))
        if not uploads and not str(fields.get("title", "")).strip():
            raise ValueError("请选择文件、粘贴通知邮件或填写稿件标题。")
        suggestions, analysis = await run_in_threadpool(desk.analyze_notice, notification_text,
                                                        analyze_notification, allow_notification_remote)
        links = await run_in_threadpool(extract_review_links, notification_text,
                                        trusted_hosts=desk.mail.settings()["download_hosts"])
        record = await run_in_threadpool(desk.pdf_call, desk.library.create_manuscript, fields, uploads, suggestions, links,
                                         roles=roles, confirmed_match_id=confirmed_match_id, previous_file_ids=previous)
        return {**desk.detail(record["id"]), "import_skipped": record.get("import_skipped", 0),
                "notification_analysis": analysis}

    @app.get("/api/manuscripts/{manuscript_id}")
    def manuscript(manuscript_id: str):
        return desk.detail(manuscript_id)

    @app.get("/api/manuscripts/{manuscript_id}/review-links/{link_id}/open")
    def open_review_link(manuscript_id: str, link_id: str):
        return RedirectResponse(desk.library.review_link(manuscript_id, link_id), status_code=303)

    @app.patch("/api/manuscripts/{manuscript_id}")
    def edit_manuscript(manuscript_id: str, fields: dict):
        desk.library.update_manuscript(manuscript_id, fields)
        return desk.detail(manuscript_id)

    @app.post("/api/manuscripts/{manuscript_id}/metadata/extract")
    def preview_metadata(manuscript_id: str, form: ManuscriptMetadataSource):
        return desk.pdf_call(desk.library.extract_manuscript_front_matter, manuscript_id, form.file_id)

    @app.post("/api/manuscripts/{manuscript_id}/files", status_code=201)
    async def add_files(manuscript_id: str, files: list[UploadFile] = File(default=[]),
                        notification_text: str = Form(default=""), inbox_selection: str = Form(default="[]"),
                        attachment_roles: str = Form(default="{}", max_length=175_000),
                        previous_file_ids: str = Form(default="{}", max_length=175_000),
                        analyze_notification: bool = Form(default=False), allow_notification_remote: bool = Form(default=False)):
        uploads = await read_uploads(files, notification_text, desk.inbox, inbox_selection)
        if not uploads:
            raise ValueError("请选择要添加的文件或粘贴通知邮件。")
        roles = file_option_map(attachment_roles, (ROLES | {"auto"}).__contains__)
        previous = file_option_map(previous_file_ids, lambda file_id: re.fullmatch(r"[0-9a-f]{32}", file_id))
        suggestions, analysis = await run_in_threadpool(desk.analyze_notice, notification_text,
                                                        analyze_notification, allow_notification_remote)
        links = await run_in_threadpool(extract_review_links, notification_text,
                                        trusted_hosts=desk.mail.settings()["download_hosts"])
        record = await run_in_threadpool(desk.pdf_call, desk.library.add_uploads, manuscript_id, uploads, suggestions, links,
                                         roles=roles, previous_file_ids=previous)
        return {**desk.detail(manuscript_id), "import_skipped": record.get("import_skipped", 0),
                "notification_analysis": analysis}

    @app.get("/api/files/{file_id}/original")
    def original(file_id: str):
        file = desk.library.get_file(file_id)
        return FileResponse(desk.library.file_path(file), media_type="application/octet-stream",
                            headers={"Content-Disposition": exports.content_disposition(file["name"])})

    @app.put("/api/files/{file_id}/reading-page", status_code=204)
    def save_page(file_id: str, form: ReadingPage):
        desk.library.save_reading_page(file_id, form.page)
        return Response(status_code=204)

    @app.post("/api/files/{file_id}/find")
    def find_text(file_id: str, form: FindText):
        query = " ".join(form.query.split())
        if not query or "\x00" in query:
            raise ValueError("请输入要查找的文字。")
        if form.page is not None:
            return {"rects": desk.pdf_call(desk.library.search_boxes, file_id, form.page, query)}
        return desk.library.search_pdf(file_id, query)

    @app.get("/api/files/{file_id}/page-layout")
    def page_layout(file_id: str, start: int = Query(default=1, ge=1), limit: int = Query(default=100, ge=1, le=256)):
        return desk.pdf_call(desk.library.pdf_layout, file_id, start, limit)

    @app.get("/api/files/{file_id}/pages/{page}/image")
    def page_image(file_id: str, page: int, scale: float = Query(default=1.5, ge=0.5, le=3),
                   width: int | None = Query(default=None, ge=64, le=MAX_PDF_RENDER_WIDTH)):
        return Response(desk.pdf_call(desk.library.render_pdf, file_id, page, scale, width), media_type="image/png")

    @app.get("/api/files/{file_id}/pages/{page}/text")
    def page_text(file_id: str, page: int):
        file = desk.library.get_file(file_id)
        if file["kind"] == "pdf":
            return desk.pdf_call(pdf_reading.read_page, desk.library.file_path(file), page)
        return desk.library.get_page(file_id, page)

    @app.get("/api/files/{file_id}/pages/{page}/words")
    def page_words(file_id: str, page: int):
        return desk.pdf_call(desk.library.pdf_text, file_id, page)

    @app.post("/api/files/{file_id}/translate-selection")
    def translate_selection(file_id: str, form: SelectionTranslation):
        if desk.library.get_file(file_id)["kind"] != "pdf":
            raise ValueError("划词翻译需要有文字层的 PDF。")
        text = form.text.strip()
        source = desk.library.get_page(file_id, form.page)["text"]
        if not translation.contains_selection(text, [source]):
            words = desk.pdf_call(desk.library.pdf_text, file_id, form.page)["words"]
            if not translation.contains_selection(text, [" ".join(word["text"] for word in words)]):
                raise ValueError("划选文字无法和本页原文匹配，请缩小范围后重试。")
        settings = desk.authorized_model(form.allow_ai, form.allow_remote, form.target)
        return translation.translate_selection(text, form.language, settings, form.allow_remote)

    def finding(artifact_id, key, file_id):
        artifact, _, view = desk.review_context(artifact_id)
        if artifact["file_id"] == file_id:
            for entry in view["issues"] + view["excluded"]:
                if entry["key"] == key:
                    return entry
        raise ValueError("意见与当前文件不匹配。")

    @app.post("/api/files/{file_id}/discuss")
    def discuss(file_id: str, form: DialogueRequest):
        if not form.allow_ai:
            raise HTTPException(403, "请先确认使用权限。")
        settings = workflow.engine_settings(desk.settings(), form.engine)
        if form.target != selection_target(settings):
            raise HTTPException(409, "模型设置已变更，请重新打开对话确认。")
        if settings["is_remote"] and not form.allow_remote:
            raise HTTPException(403, "请确认允许发送本次对话和相关稿件片段。")
        if not form.question.strip():
            raise ValueError("请输入问题。")
        file = desk.library.get_file(file_id)
        review = []
        if form.review_keys:
            if not form.artifact_id or form.key or form.selection:
                raise ValueError("请单独选择需要讨论的审稿意见。")
            artifact, _, view = desk.review_context(form.artifact_id)
            if artifact["file_id"] != file_id:
                raise ValueError("审稿版本与论文文件不一致。")
            allowed = {row["key"]: row for row in view["issues"] + view["excluded"] if row["source"] == "ai"}
            for key in dict.fromkeys(form.review_keys):
                if key not in allowed:
                    raise ValueError("该意见已变更，请重新选择。")
                row = allowed[key]
                review.append(dict(number=int(key.split(":")[1])+1, page=row.get("page"),
                                   comment=(row.get("comment_zh") or row["comment"])[:350],
                                   english=(row.get("comment_en") or "")[:420],
                                   quote=(row.get("quote") or "")[:180],
                                   recommended=bool(row.get("recommended")), decision=row.get("decision")))
        issue = finding(form.artifact_id, form.key, file_id) if form.key else None
        pages, extraction = desk.review_source(file, lambda: None)
        source = {p["page"]: p["text"] for p in pages if p["text"].strip()}
        if not source:
            raise ValueError("该文件没有可供复核的文字，请先检查 OCR 结果。")
        client = workflow.ChatClient(settings, form.allow_remote)
        return review_followup.discuss(client, source, form.question, [m.model_dump() for m in form.history],
                                       issue, form.selection, review, reading=form.reading,
                                       article_type=form.article_type, extraction=extraction, total_pages=file["page_count"])

    @app.post("/api/artifacts/{artifact_id}/revise-candidate")
    def revise_candidate(artifact_id: str, form: CandidateRevision):
        with desk.lock:
            artifact, manuscript, _ = desk.review_context(artifact_id)
            item = finding(artifact_id, form.key, artifact["file_id"])
            if not form.en.strip() or not form.zh.strip():
                raise ValueError("请保留中英文两种表述。")
            if (form.previous_zh, form.previous_en) != (item["comment_zh"], item["comment_en"]):
                raise HTTPException(409, "这条意见已经被编辑，请刷新后重新核对。")
            edit = dict(original=item["comment"], comment_zh=form.zh.strip(), comment_en=form.en.strip(),
                        revised=True)
            updated = desk.state.update_review_fields(artifact_id, {"candidate_overrides": {form.key: edit}})
            return reports.candidate_review(updated, manuscript)

    @app.get("/api/jobs/{job_id}/diagnostics")
    def job_diagnostics(job_id: str, category: str = "other", key: str = "", download: bool = False,
                        where: str = "unknown", expected: str = "unknown"):
        job = desk.state.job(job_id)
        artifacts = [a for a in desk.state.artifacts(job["manuscript_id"]) if a["job_id"] == job_id]
        latest = next((a for a in artifacts if a["kind"] == "review"), artifacts[0] if artifacts else None)
        data = desk.state.artifact(latest["id"])["data"] if latest else {}
        item = finding(latest["id"], key, job["file_id"]) if key and latest else None
        result = diagnostics.report(job, data, category, item, where, expected)
        headers = {"Content-Disposition": 'attachment; filename="ReviewDesk-diagnostics.json"'} if download else {}
        return Response(json.dumps(result, ensure_ascii=False, indent=2), media_type="application/json", headers=headers)

    @app.get("/api/files/{file_id}/annotated.pdf")
    def annotated_pdf(file_id: str):
        file = desk.library.get_file(file_id)
        manuscript = desk.library.get_manuscript(file["manuscript_id"])
        marks = [item for item in manuscript["annotations"] if item["file_id"] == file_id]
        return Response(desk.pdf_call(desk.library.annotated_pdf, file_id, marks), media_type="application/pdf",
                        headers={"Content-Disposition": exports.content_disposition(Path(file["name"]).stem + "-批注.pdf")})

    @app.post("/api/manuscripts/{manuscript_id}/annotations", status_code=201)
    def add_annotation(manuscript_id: str, fields: dict):
        fields["source"] = "manual"
        if fields.get("quote") and not fields.get("rects"):
            file = desk.library.get_file(fields.get("file_id", ""))
            if file["manuscript_id"] != manuscript_id:
                raise KeyError("找不到该稿件的附件")
            if file["kind"] == "pdf":
                page = fields.get("page", 1)
                if type(page) is not int:
                    raise ValueError("PDF 页码需为整数。")
                fields["rects"] = desk.pdf_call(desk.library.locate_quote, file["id"], page, fields["quote"])
        return desk.library.add_annotation(manuscript_id, fields)

    @app.patch("/api/manuscripts/{manuscript_id}/annotations/{annotation_id}")
    def edit_annotation(manuscript_id: str, annotation_id: str, fields: dict):
        fields.pop("source", None)
        return desk.library.update_annotation(manuscript_id, annotation_id, fields)

    @app.delete("/api/manuscripts/{manuscript_id}/annotations/{annotation_id}", status_code=204)
    def remove_annotation(manuscript_id: str, annotation_id: str):
        desk.library.delete_annotation(manuscript_id, annotation_id)
        return Response(status_code=204)

    @app.post("/api/manuscripts/{manuscript_id}/jobs", status_code=202)
    def start_job(manuscript_id: str, form: JobRequest):
        return desk.start_job(manuscript_id, form)

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str):
        return desk.state.job(job_id)

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str):
        return desk.cancel_job(job_id)

    @app.post("/api/manuscripts/{manuscript_id}/report", status_code=201)
    def draft_report(manuscript_id: str, form: ReportRequest):
        record = desk.library.get_manuscript(manuscript_id)
        marks = record["annotations"] if form.include_annotations else []
        file_names = {file["id"]: file["name"] for file in record["files"]}
        comments = [{**mark, "comment": f"{file_names.get(mark['file_id'], '')}: {mark['comment']}",
                     "verified": True} for mark in marks]
        report = {"template": form.template, "language": form.language, "summary": "", "strengths": [],
                  "major_comments": [mark for mark in comments if mark["severity"] in {"major", "critical"}],
                  "minor_comments": [mark for mark in comments if mark["severity"] not in {"major", "critical"}],
                  "confidential_comments": "", "recommendation": ""}
        report["markdown"] = workflow.render_review(report, record)
        return desk.state.add_artifact(manuscript_id, None, "review", form.language, report)

    @app.post("/api/manuscripts/{manuscript_id}/complete-review")
    def complete_review(manuscript_id: str, form: CompleteReviewRequest):
        source = desk.state.artifact(form.artifact_id) if form.artifact_id else None
        if source and (source["manuscript_id"] != manuscript_id or source["kind"] not in {"review", "report"}):
            raise ValueError("请选择当前稿件的审稿意见版本。")
        markdown = form.markdown if form.markdown is not None else (source["data"].get("markdown") if source else None)
        if not isinstance(markdown, str) or not markdown.strip():
            raise ValueError("请选择有内容的审稿意见版本，或粘贴最终审稿意见。")
        desk.library.complete_review(manuscript_id, source, markdown, form.previous_final_artifact_id)
        return desk.detail(manuscript_id)

    @app.get("/api/artifacts/{artifact_id}")
    def artifact(artifact_id: str):
        return desk.artifact(artifact_id)

    @app.get("/api/artifacts/{artifact_id}/candidates")
    def report_candidates(artifact_id: str, reader: bool = False):
        artifact, manuscript, view = desk.review_context(artifact_id)
        if reader and artifact["file_id"] and not artifact["data"].get("external_review"):
            file = desk.library.get_file(artifact["file_id"])
            if file["kind"] == "pdf" and file["manuscript_id"] == manuscript["id"]:
                # Historical versions only stored coordinates for recommended annotations.
                old = {(m["page"], m["quote"], m["comment"]): m for m in manuscript["annotations"]
                       if m["file_id"] == file["id"] and m["source"] == "ai"}
                missing_rects = []
                for issue in view["issues"]:
                    if issue["source"] != "ai":
                        continue
                    page = issue.get("page")
                    mark = old.get((page, issue.get("quote"), issue.get("comment")))
                    if mark:
                        issue.update(annotation_id=mark["id"], rects=mark["rects"])
                    elif ("rects" not in issue and issue["verified"] and not issue.get("ocr_quote")
                          and isinstance(page, int) and 1 <= page <= file["page_count"]):
                        missing_rects.append(issue)
                if missing_rects:
                    desk.pdf_call(desk.library.locate_candidates, file["id"], missing_rects)
        return view

    @app.post("/api/artifacts/{artifact_id}/vote")
    def vote_candidate(artifact_id: str, form: CandidateVote):
        with desk.lock:
            artifact, manuscript, view = desk.review_context(artifact_id)
            candidate = next((i for i in view["issues"] + view["excluded"] if i["key"] == form.key), None)
            if not candidate:
                raise ValueError("该版本没有这条意见。")
            if form.decision == "accepted" and candidate.get("requires_check") and not form.confirmed:
                raise ValueError("请先人工核对这条意见的原文证据。")
            decisions = dict(artifact["data"].get("decisions", {}))
            if form.decision == "pending":
                decisions.pop(form.key, None)
            else:
                decisions[form.key] = form.decision
            updated = desk.state.update_review_fields(artifact_id, {"decisions": decisions})
            fresh = reports.candidate_review(updated, manuscript)
            return {"key": form.key, "decision": form.decision, "selected": fresh["selected"]}

    @app.post("/api/artifacts/{artifact_id}/compose", status_code=201)
    def compose_report(artifact_id: str, form: ReportComposition):
        artifact, record, view = desk.review_context(artifact_id)
        report = reports.compose(artifact, record, view, **form.model_dump())
        language = {"bilingual": "中英双语", "zh": "简体中文", "en": "English"}[form.display_language]
        return desk.state.add_artifact(record["id"], artifact["file_id"], "review", language, report, artifact["model"])

    @app.post("/api/artifacts/{artifact_id}/bilingual")
    def bilingual_report(artifact_id: str, form: BilingualRequest):
        _, record, view = desk.review_context(artifact_id)
        chosen = reports.selected_issues(view, form.selected)
        settings = desk.authorized_model(form.allow_ai, form.allow_remote)
        localization = workflow.bilingual_review({**view, "issues": chosen}, settings, allow_remote=form.allow_remote,
                                                   condense=True)
        updates = {key: localization[key] for key in ("summary_zh", "summary_en", "decision_reason_zh", "decision_reason_en")
                   if localization.get(key)}
        updates["candidate_overrides"] = {item["key"]: {"original": item["comment"],
                                                      **{field: item[field] for field in reports.BILINGUAL_FIELDS if item.get(field)}}
                                          for item in localization["issues"]}
        artifact = desk.state.update_review_fields(artifact_id, updates)
        return reports.candidate_review(artifact, record)

    @app.post("/api/review-handoff")
    def review_handoff(form: ReportEdit):
        return exports.review_handoff(form.markdown)

    @app.patch("/api/artifacts/{artifact_id}")
    def edit_report(artifact_id: str, form: ReportEdit):
        return desk.state.update_report(artifact_id, **form.model_dump())

    @app.put("/api/artifacts/{artifact_id}/recovery")
    def save_recovery(artifact_id: str, form: RecoveryEdit):
        return desk.state.save_recovery(artifact_id, form.session_id, form.markdown)

    @app.get("/api/artifacts/{artifact_id}/recovery/{token}")
    def get_recovery(artifact_id: str, token: str):
        return desk.state.recovery(artifact_id, token)

    @app.delete("/api/artifacts/{artifact_id}/recovery/{token}", status_code=204)
    def discard_recovery(artifact_id: str, token: str):
        desk.state.discard_recovery(artifact_id, token)

    @app.get("/api/artifacts/{artifact_id}/download")
    def download_artifact(artifact_id: str, format: Literal["md", "pdf", "docx"] = "md", include_editor: bool = False):
        artifact = desk.artifact(artifact_id)
        record = desk.library.get_manuscript(artifact["manuscript_id"])
        markdown = exports.artifact_markdown(artifact, record, include_editor)
        suffix = "译文" if artifact["kind"] == "translation" else ("内部审稿意见" if include_editor else "审稿意见")
        if artifact["kind"] == "final_review":
            suffix = "最终" + suffix
        filename = f"{str(record.get('manuscript_number') or record['title'])[:75]}-{suffix}.{format}"
        if format == "pdf":
            data, mime = exports.as_pdf(markdown, suffix), "application/pdf"
        elif format == "docx":
            data, mime = exports.as_docx(markdown), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            data, mime = markdown, "text/markdown; charset=utf-8"
        return Response(data, media_type=mime, headers={"Content-Disposition": exports.content_disposition(filename)})

    @app.get("/api/calendar.ics")
    def calendar():
        return Response(exports.calendar_ics(desk.library.list_manuscripts()), media_type="text/calendar; charset=utf-8",
                        headers={"Content-Disposition": exports.content_disposition("审稿截止日期.ics")})

    @app.get("/api/manuscripts/{manuscript_id}/bibliography")
    def bibliography(manuscript_id: str, format: Literal["ris", "bib"] = "ris"):
        row = desk.library.get_manuscript(manuscript_id)
        return Response(exports.bibliography(row, format), media_type="text/plain; charset=utf-8",
                        headers={"Content-Disposition": exports.content_disposition(f"{row['id'][:8]}.{format}")})

    @app.get("/api/settings")
    def get_settings():
        settings = workflow.public_settings(desk.settings())
        return {**settings, "selection_target": selection_target(settings), "supports_notification_analysis": True,
                "codex_target": selection_target(workflow.engine_settings({}, "codex")),
                "can_hybrid": workflow.official_deepseek(settings["provider"], settings["base_url"]),
                "local_ocr_available": desk.ocr.status()["available"]}

    @app.put("/api/settings")
    def update_settings(fields: dict):
        settings = desk.save_settings(fields)
        return {**settings, "selection_target": selection_target(settings), "supports_notification_analysis": True}

    @app.post("/api/settings/test")
    def test_settings(form: RemoteConsent):
        return workflow.test_connection(desk.settings(), allow_remote=form.allow_remote)

    app.mount("/assets", StaticFiles(directory=WEB, check_dir=False), name="assets")
    return app
