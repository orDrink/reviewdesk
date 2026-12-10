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
        return [dict(row) for row in rows]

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

    def update_report(self, artifact_id: str, markdown: str) -> dict:
        return self.update_review_fields(artifact_id, {"markdown": markdown, "edited": True})
