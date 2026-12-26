"""Persistent workflow history, artifacts, and non-secret model settings."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return uuid4().hex


class ReportChanged(ValueError):
    """The saved text or a recovery copy changed while the editor was open."""


class WorkflowState:
    def __init__(self, data_dir: Path):
        data_dir.mkdir(parents=True, exist_ok=True)
        self.path = data_dir / "workflow.sqlite3"
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS inbox_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1), path TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS mail_subscription (
                    id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, manuscript_id TEXT NOT NULL, file_id TEXT NOT NULL,
                    mode TEXT NOT NULL, state TEXT NOT NULL, progress REAL NOT NULL DEFAULT 0,
                    message TEXT NOT NULL, error TEXT NOT NULL DEFAULT '', model TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_run_per_manuscript
                    ON jobs(manuscript_id) WHERE state IN ('queued', 'running');
                CREATE TABLE IF NOT EXISTS artifacts (
                    id TEXT PRIMARY KEY, manuscript_id TEXT NOT NULL, file_id TEXT,
                    job_id TEXT, kind TEXT NOT NULL, model TEXT NOT NULL, language TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, data TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS artifacts_by_manuscript
                    ON artifacts(manuscript_id, created_at);
                CREATE TABLE IF NOT EXISTS review_recovery (
                    artifact_id TEXT NOT NULL, session_id TEXT NOT NULL,
                    token TEXT UNIQUE NOT NULL, updated_at TEXT NOT NULL, markdown TEXT NOT NULL,
                    PRIMARY KEY (artifact_id, session_id)
                );
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def recover_interrupted(self):
        with self.connect() as db:
            db.execute("""UPDATE jobs SET state = 'failed', message = ?, error = ?, updated_at = ?
                          WHERE state IN ('queued', 'running')""",
                       ("上次运行中断", "应用关闭或重启。可以重新启动任务。", now()))

    def settings(self) -> dict:
        with self.connect() as db:
            result = db.execute("SELECT data FROM settings WHERE id = 1").fetchone()
        return json.loads(result["data"]) if result else {}

    def save_settings(self, settings: dict):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO settings (id, data) VALUES (1, ?)",
                       (json.dumps(settings, ensure_ascii=False),))

    def inbox_path(self) -> str:
        with self.connect() as db:
            row = db.execute("SELECT path FROM inbox_settings WHERE id = 1").fetchone()
        return row["path"] if row else ""

    def set_inbox_path(self, path: str):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO inbox_settings (id, path) VALUES (1, ?)", (path,))

    def mail_subscription(self) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT data FROM mail_subscription WHERE id = 1").fetchone()
        return json.loads(row["data"]) if row else {}

    def save_mail_subscription(self, data: dict):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO mail_subscription (id, data) VALUES (1, ?)",
                       (json.dumps(data, ensure_ascii=False),))

    def jobs(self, manuscript_id: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("""SELECT * FROM jobs WHERE manuscript_id = ?
                ORDER BY created_at DESC, rowid DESC LIMIT 30""", (manuscript_id,)).fetchall()
        return [dict(row) for row in rows]

    def job(self, job_id: str) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise KeyError("找不到任务")
        return dict(row)

    def create_job(self, manuscript_id: str, file_id: str, mode: str, model: str) -> dict:
        job_id, stamp = new_id(), now()
        with self.connect() as db:
            db.execute("""INSERT INTO jobs (id, manuscript_id, file_id, mode, state, message,
                model, created_at, updated_at) VALUES (?, ?, ?, ?, 'queued', ?, ?, ?, ?)""",
                (job_id, manuscript_id, file_id, mode, "已排队", model, stamp, stamp))
        return self.job(job_id)

    def update_job(self, job_id: str, state: str, progress: float, message: str, error: str = ""):
        with self.connect() as db:
            db.execute("""UPDATE jobs SET state = ?, progress = ?, message = ?, error = ?, updated_at = ?
                WHERE id = ? AND state IN ('queued', 'running')""",
                (state, progress, message, error, now(), job_id))

    @staticmethod
    def _insert_artifact(db, manuscript_id, file_id, job_id, kind, model, language, data) -> str:
        artifact_id, stamp = new_id(), now()
        db.execute("""INSERT INTO artifacts (id, manuscript_id, file_id, job_id, kind, model,
            language, created_at, updated_at, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (artifact_id, manuscript_id, file_id, job_id, kind, model, language,
             stamp, stamp, json.dumps(data, ensure_ascii=False)))
        return artifact_id

    def finish_job(self, job: dict, outputs: list[tuple[str, str, dict]], message: str) -> bool:
        with self.connect() as db:
            completed = db.execute("""UPDATE jobs SET state = 'completed', progress = 1, message = ?, updated_at = ?
                WHERE id = ? AND state IN ('queued', 'running')""", (message, now(), job["id"]))
            if completed.rowcount != 1:
                return False
            for kind, language, data in outputs:
                self._insert_artifact(db, job["manuscript_id"], job["file_id"], job["id"],
                                      kind, job["model"], language, data)
            return True

    def add_artifact(self, manuscript_id: str, file_id: str | None, kind: str, language: str, data: dict, model: str = ""):
        with self.connect() as db:
            artifact_id = self._insert_artifact(db, manuscript_id, file_id, None, kind, model, language, data)
        return self.artifact(artifact_id)

    def artifacts(self, manuscript_id: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("""SELECT id, manuscript_id, file_id, job_id, kind, model, language,
                created_at, updated_at FROM artifacts WHERE manuscript_id = ?
                ORDER BY created_at DESC, rowid DESC""", (manuscript_id,)).fetchall()
            copies = db.execute("""SELECT r.artifact_id, r.session_id, r.token, r.updated_at,
                    length(r.markdown) AS chars FROM review_recovery r
                JOIN artifacts a ON a.id = r.artifact_id WHERE a.manuscript_id = ?
                ORDER BY r.updated_at DESC, r.rowid DESC""", (manuscript_id,)).fetchall()
        versions = {row["id"]: dict(row) for row in rows}
        for copy in copies:
            versions[copy["artifact_id"]].setdefault("recoveries", []).append(dict(copy))
        return list(versions.values())

    def artifact(self, artifact_id: str) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
        if row is None:
            raise KeyError("找不到成果")
        result = dict(row)
        result["data"] = json.loads(result["data"])
        return result

    def update_review_fields(self, artifact_id: str, fields: dict) -> dict:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT kind, data FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
            if row is None:
                raise KeyError("找不到成果")
            if row["kind"] != "review":
                raise ValueError("只有审稿意见可以编辑。")
            data = json.loads(row["data"])
            if "candidate_overrides" in fields:
                fields = {**fields, "candidate_overrides": {**(data.get("candidate_overrides") or {}),
                                                             **fields["candidate_overrides"]}}
            data.update(fields)
            db.execute("UPDATE artifacts SET data = ?, updated_at = ? WHERE id = ?",
                       (json.dumps(data, ensure_ascii=False), now(), artifact_id))
        return self.artifact(artifact_id)

    @staticmethod
    def _review_row(db, artifact_id, *, kind_only=False):
        columns = "kind" if kind_only else "*"
        row = db.execute(f"SELECT {columns} FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
        if row is None:
            raise KeyError("找不到审稿意见。")
        if row["kind"] not in {"review", "report"}:
            raise ValueError("只能编辑审稿意见草稿。")
        return row

    def save_recovery(self, artifact_id: str, session_id: str, markdown: str | None) -> dict:
        """Keep at most one checkpoint per window and version, outside exportable artifacts."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            # The editor sends null on undo. Don't parse the entire AI report on each pause.
            self._review_row(db, artifact_id, kind_only=True)
            if markdown is None:
                db.execute("DELETE FROM review_recovery WHERE artifact_id = ? AND session_id = ?",
                           (artifact_id, session_id))
                return {"token": ""}
            token, stamp = new_id(), now()
            db.execute("""INSERT INTO review_recovery (artifact_id, session_id, token, updated_at, markdown)
                          VALUES (?, ?, ?, ?, ?) ON CONFLICT(artifact_id, session_id)
                          DO UPDATE SET token = excluded.token, updated_at = excluded.updated_at,
                                        markdown = excluded.markdown""", (artifact_id, session_id, token, stamp, markdown))
            return {"token": token, "updated_at": stamp}

    def recovery(self, artifact_id: str, token: str) -> dict:
        with self.connect() as db:
            row = db.execute("""SELECT r.markdown, a.data FROM review_recovery r
                                JOIN artifacts a ON r.artifact_id = a.id
                                WHERE r.artifact_id = ? AND r.token = ? AND a.kind IN ('review','report')""",
                             (artifact_id, token)).fetchone()
        if row is None:
            raise ReportChanged("这份暂存已更新或已清除，请重新打开暂存列表。")
        return {"markdown": row["markdown"], "saved_markdown": json.loads(row["data"]).get("markdown", "")}

    @staticmethod
    def _discard_recovery(db, artifact_id, token, text=None):
        deleted = db.execute("""DELETE FROM review_recovery WHERE artifact_id = ? AND token = ?
                                AND (? IS NULL OR markdown = ?)""", (artifact_id, token, text, text))
        if not deleted.rowcount:
            raise ReportChanged("这份暂存已更新或已清除，请重新打开暂存列表。")

    def discard_recovery(self, artifact_id: str, token: str):
        with self.connect() as db:
            self._discard_recovery(db, artifact_id, token)

    def update_report(self, artifact_id: str, markdown: str, *, expected_markdown: str | None = None,
                      as_copy: bool = False, recovery_session: str = "", recovery_token: str = "") -> dict:
        if not markdown.strip():
            raise ValueError("请填写审稿意见。")
        # Compare only the text. A vote can change updated_at, and two saves may share a second.
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._review_row(db, artifact_id)
            data = json.loads(row["data"])
            if not as_copy and expected_markdown is not None and data.get("markdown", "") not in (expected_markdown, markdown):
                raise ReportChanged("其他窗口已保存新的正文，本次未覆盖。请将当前修订另存为新版本。")
            if recovery_token:
                if not as_copy or recovery_session:
                    raise ValueError("暂存副本只能恢复为新版本。")
                self._discard_recovery(db, artifact_id, recovery_token, markdown)
            if recovery_session:
                db.execute("DELETE FROM review_recovery WHERE artifact_id = ? AND session_id = ?",
                           (artifact_id, recovery_session))
            data.update(markdown=markdown, edited=True)
            if as_copy:
                data["copied_from_id"] = artifact_id
                artifact_id = self._insert_artifact(db, row["manuscript_id"], row["file_id"], None,
                                                    "review", row["model"], row["language"], data)
            else:
                db.execute("UPDATE artifacts SET data = ?, updated_at = ? WHERE id = ?",
                           (json.dumps(data, ensure_ascii=False), now(), artifact_id))
            saved = dict(self._review_row(db, artifact_id))
            saved["data"] = data
            return saved
