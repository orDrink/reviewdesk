"""Local single-user HTTP API and background workflow runner."""

import json
import logging
import os
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
from threading import Event, RLock
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool

from . import __version__, exports, reports, translation, workflow
from .inbox import InboxChanged, PdfInbox
from .mail_source import extract_review_links
from .mail_subscription import MailSubscription
from .state import WorkflowState
from .storage import MAX_PDF_RENDER_WIDTH, FinalReviewChanged, Storage
from .storage_imports import pasted_notification


LOG = logging.getLogger(__name__)
WEB = Path(__file__).with_name("web")
DEFAULT_DATA_DIR = WEB.parent.parent / "data"
DEFAULTS = {"provider": "ollama", "base_url": "http://127.0.0.1:11434/v1", "model": "",
            "api_key_env": "", "timeout": 120}
MAX_UPLOAD = 150 * 1024 ** 2
HOSTS = {"127.0.0.1", "localhost", "::1"}
LANGUAGES = re.compile(r"^[\w .()（）\-]{1,40}$")


class JobRequest(BaseModel):
    file_id: str = Field(min_length=1, max_length=100)
    mode: Literal["review", "translate", "full"]
    language: str = Field(default="简体中文", pattern=LANGUAGES.pattern, max_length=40)
    review_language: str | None = Field(default=None, pattern=LANGUAGES.pattern, max_length=40)
    translation_scope: Literal["front_matter", "full"] = "front_matter"
    template: Literal["journal", "short", "zh"] = "journal"
    allow_ai: StrictBool = False
    allow_remote: StrictBool = False


class ReportRequest(BaseModel):
    template: Literal["journal", "short", "zh"] = "journal"
    language: str = Field(default="English", pattern=LANGUAGES.pattern, max_length=40)
    include_annotations: StrictBool = False


class ReportEdit(BaseModel):
    markdown: str = Field(min_length=1, max_length=1_000_000)


class CompleteReviewRequest(BaseModel):
    artifact_id: str | None = Field(default=None, min_length=1, max_length=100)
    markdown: str | None = Field(default=None, max_length=1_000_000)
    previous_final_artifact_id: str | None = Field(default=None, min_length=1, max_length=100)


class ReportComposition(BaseModel):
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


class RemoteConsent(BaseModel):
    allow_remote: StrictBool = False


class InboxSettings(BaseModel):
    path: str = Field(default="", max_length=2048)


class ManuscriptMetadataSource(BaseModel):
    file_id: str | None = Field(default=None, min_length=1, max_length=100)


class Interrupted(Exception):
    pass


def selection_target(settings: dict) -> str:
    parts = [settings[key] for key in ("provider", "base_url", "model")]
    return sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


class Desk:
    def __init__(self, data_dir: Path, inbox_dir: Path | None = None):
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

    def pdf_call(self, operation, *args):
        # Keep MuPDF calls on one thread, including the initial import extraction.
        return self.pdf_executor.submit(operation, *args).result()

    def settings(self) -> dict:
        with self.lock:
            return {**DEFAULTS, **self.state.settings(), "api_key": self.key}

    def save_settings(self, changes: dict) -> dict:
        with self.lock:
            previous = self.settings()
            sanitized = {key: changes[key] for key in (*DEFAULTS, "api_key") if key in changes}
            merged = {**previous, **sanitized}
            if "provider" in changes and changes["provider"] != previous["provider"] and "base_url" not in changes:
                merged["base_url"] = ""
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
            settings = workflow.validate_settings(self.settings())
            if not settings.get("model"):
                raise ValueError("请先在模型设置中填写模型名称。")
            if workflow.public_settings(settings).get("is_remote") and not form.allow_remote:
                raise HTTPException(403, "需要明确授权将本次任务所用的稿件正文发送给所选模型服务。")
            workflow.ChatClient(settings, form.allow_remote)
            try:
                job = self.state.create_job(manuscript_id, form.file_id, form.mode, settings["model"])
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
            progress(0.01, "正在读取稿件正文")
            file = self.library.get_file(file_id)
            manuscript = self.library.get_manuscript(manuscript_id)
            pages = self.library.get_pages(file_id)
            metadata = {key: manuscript.get(key, "") for key in ("title", "journal", "manuscript_number")}
            translating = form.mode in {"translate", "full"}
            translated_front = None
            if translating:
                progress(0.03, "正在提取并翻译题目、关键词和摘要")
                hints = {**metadata, "abstract": manuscript.get("abstract", ""), "keywords": manuscript.get("keywords", "")}
                if manuscript.get("metadata_sources", {}).get("title", "").startswith("文件名"):
                    hints["title"] = ""
                translated_front = translation.front_matter(
                    pages, hints, form.language, settings, form.allow_remote, check_cancelled=check_cancelled
                )
            run_main = form.mode in {"review", "full"} or form.translation_scope == "full"
            if run_main:
                mode = "review" if form.mode == "full" and form.translation_scope == "front_matter" else form.mode
                output = workflow.run_workflow(mode=mode, pages=pages, settings=settings, metadata=metadata,
                                               language=form.language, review_language=form.review_language,
                                               template=form.template, allow_remote=form.allow_remote,
                                               progress=(lambda value, message: progress(0.15 + 0.8 * value, message)) if translating else progress,
                                               check_cancelled=check_cancelled)
            else:
                output = {"coverage": {"total_pages": len(pages), "text_pages": sum(bool(page["text"]) for page in pages),
                                       "translated_pages": 0, "missing_pages": []}}
            progress(0.97, "正在核对原文位置并保存成果")
            marks = []
            coverage = output.setdefault("coverage", {})
            physical_pages = max(file["page_count"], len(pages))
            coverage["total_pages"] = physical_pages
            if physical_pages > len(pages):
                coverage["unindexed_pages"] = physical_pages - len(pages)
            for issue in output.get("issues", []):
                check_cancelled()
                if not issue.get("verified"):
                    continue
                if issue.get("recommended") is False:
                    continue
                rects = self.pdf_call(self.library.locate_quote, file_id, issue["page"], issue["quote"]) if file["kind"] == "pdf" else []
                issue["pdf_located"] = bool(rects)
                if file["kind"] == "pdf":
                    marks.append({**issue, "file_id": file_id, "rects": rects, "source": "ai"})
            coverage["pdf_located_issues"] = sum(bool(mark["rects"]) for mark in marks)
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
                        coverage.get("missing_pages") or coverage.get("unindexed_pages")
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
                       inbox_selection: str) -> list[tuple[str, bytes]]:
    if len(inbox_selection) > 100_000:
        raise ValueError("收件文件选择过多，请重新选择。")
    try:
        tokens = json.loads(inbox_selection)
    except json.JSONDecodeError as error:
        raise ValueError("收件文件选择无效，请刷新列表后重试。") from error
    if not isinstance(tokens, list) or any(not isinstance(token, str) or len(token) > 1600 for token in tokens):
        raise ValueError("收件文件选择无效，请刷新列表后重试。")
    uploads = [pasted_notification(notification_text)] if notification_text.strip() else []
    total = sum(len(payload) for _, payload in uploads)
    if len(files) + len(uploads) + len(tokens) > 60:
        raise HTTPException(413, "每次最多导入 60 个文件。")
    for file in files:
        payload = await file.read(MAX_UPLOAD - total + 1)
        total += len(payload)
        if total > MAX_UPLOAD:
            raise HTTPException(413, "导入文件合计超过 150 MB。")
        if not payload:
            raise ValueError(f"不能添加空文件：{file.filename or '未命名'}")
        uploads.append((file.filename or "untitled", payload))
    if tokens:
        uploads.extend(await run_in_threadpool(inbox.read, tokens, MAX_UPLOAD - total))
    return uploads


def object_json(value: str) -> dict:
    result = json.loads(value)
    if not isinstance(result, dict):
        raise ValueError("稿件信息需要为 JSON 对象。")
    return result


def create_app(data_dir: Path | str | None = None, *, inbox_dir: Path | None = None,
               start_mail: bool = True) -> FastAPI:
    directory = Path(data_dir or os.environ.get("REVIEWDESK_DATA_DIR") or DEFAULT_DATA_DIR).resolve()
    desk = Desk(directory, inbox_dir)

    @asynccontextmanager
    async def lifespan(_app):
        desk.state.recover_interrupted()
        desk.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reviewdesk")
        desk.pdf_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reviewdesk-pdf")
        if start_mail:
            desk.mail.start()
        try:
            yield
        finally:
            if start_mail:
                desk.mail.close()
            for job_id in list(desk.events):
                desk.cancel_job(job_id)
            desk.executor.shutdown(wait=False, cancel_futures=True)
            desk.pdf_executor.shutdown(wait=True, cancel_futures=False)

    app = FastAPI(title="ReviewDesk 审稿台", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.desk = desk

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
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if origin and origin != f"{request.url.scheme}://{request.headers['host']}":
                return JSONResponse({"detail": "跨来源请求已阻止。"}, 403)
            length = request.headers.get("content-length", "")
            if length.isdecimal() and int(length) > MAX_UPLOAD + 1024 ** 2:
                return JSONResponse({"detail": "请求过大。"}, 413)
        response = await call_next(request)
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

    @app.get("/api/manuscripts")
    def manuscripts(q: str = Query(default="", max_length=500), status: str = Query(default="", max_length=30)):
        return desk.library.list_manuscripts(q, status)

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

    @app.post("/api/manuscripts", status_code=201)
    async def add_manuscript(files: list[UploadFile] = File(default=[]), metadata: str = Form(default="{}"),
                             notification_text: str = Form(default=""), inbox_selection: str = Form(default="[]"),
                             analyze_notification: bool = Form(default=False), allow_notification_remote: bool = Form(default=False)):
        uploads = await read_uploads(files, notification_text, desk.inbox, inbox_selection)
        fields = object_json(metadata)
        if not uploads and not str(fields.get("title", "")).strip():
            raise ValueError("请选择文件、粘贴通知邮件或填写稿件标题。")
        suggestions, analysis = await run_in_threadpool(desk.analyze_notice, notification_text,
                                                        analyze_notification, allow_notification_remote)
        links = await run_in_threadpool(extract_review_links, notification_text,
                                        trusted_hosts=desk.mail.settings()["download_hosts"])
        record = await run_in_threadpool(desk.pdf_call, desk.library.create_manuscript, fields, uploads, suggestions, links)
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
                        analyze_notification: bool = Form(default=False), allow_notification_remote: bool = Form(default=False)):
        uploads = await read_uploads(files, notification_text, desk.inbox, inbox_selection)
        if not uploads:
            raise ValueError("请选择要添加的文件或粘贴通知邮件。")
        suggestions, analysis = await run_in_threadpool(desk.analyze_notice, notification_text,
                                                        analyze_notification, allow_notification_remote)
        links = await run_in_threadpool(extract_review_links, notification_text,
                                        trusted_hosts=desk.mail.settings()["download_hosts"])
        record = await run_in_threadpool(desk.pdf_call, desk.library.add_uploads, manuscript_id, uploads, suggestions, links)
        return {**desk.detail(manuscript_id), "import_skipped": record.get("import_skipped", 0),
                "notification_analysis": analysis}

    @app.get("/api/files/{file_id}/original")
    def original(file_id: str):
        file = desk.library.get_file(file_id)
        return FileResponse(desk.library.file_path(file), media_type="application/octet-stream",
                            headers={"Content-Disposition": exports.content_disposition(file["name"])})

    @app.get("/api/files/{file_id}/page-layout")
    def page_layout(file_id: str, start: int = Query(default=1, ge=1), limit: int = Query(default=100, ge=1, le=256)):
        return desk.pdf_call(desk.library.pdf_layout, file_id, start, limit)

    @app.get("/api/files/{file_id}/pages/{page}/image")
    def page_image(file_id: str, page: int, scale: float = Query(default=1.5, ge=0.5, le=3),
                   width: int | None = Query(default=None, ge=64, le=MAX_PDF_RENDER_WIDTH)):
        return Response(desk.pdf_call(desk.library.render_pdf, file_id, page, scale, width), media_type="image/png")

    @app.get("/api/files/{file_id}/pages/{page}/text")
    def page_text(file_id: str, page: int):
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
    def report_candidates(artifact_id: str):
        return desk.review_context(artifact_id)[2]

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

    @app.patch("/api/artifacts/{artifact_id}")
    def edit_report(artifact_id: str, form: ReportEdit):
        return desk.state.update_report(artifact_id, form.markdown)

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
        return {**settings, "selection_target": selection_target(settings), "supports_notification_analysis": True}

    @app.put("/api/settings")
    def update_settings(fields: dict):
        settings = desk.save_settings(fields)
        return {**settings, "selection_target": selection_target(settings), "supports_notification_analysis": True}

    @app.post("/api/settings/test")
    def test_settings(form: RemoteConsent):
        return workflow.test_connection(desk.settings(), allow_remote=form.allow_remote)

    app.mount("/assets", StaticFiles(directory=WEB, check_dir=False), name="assets")
    return app
