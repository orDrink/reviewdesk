"""Local scheduler for read-only review email subscriptions."""

import logging
import os
from hashlib import sha256
from threading import Event, RLock, Thread
from time import monotonic

from .mail_download import download_pdf
from .mail_source import MAIL_DEFAULTS, MailSource, MailSourceError, validate_settings
from .state import now


LOG = logging.getLogger(__name__)
STATUS_DEFAULTS = {
    "last_checked_at": "", "last_success_at": "", "last_error": "",
    "last_imported": 0, "last_downloaded": 0, "last_scanned": 0, "has_more": False,
}
SCAN_SETTINGS = ("host", "port", "username", "folder", "lookback_days", "sender_filters", "subject_keywords")
ACCOUNT_SETTINGS = SCAN_SETTINGS[:4]


class MailSubscription:
    def __init__(self, state, library, pdf_call):
        self.state = state
        self.library = library
        self.pdf_call = pdf_call
        self.lock = RLock()
        self.wake = Event()
        self.stop = Event()
        self.worker = None
        self.password = ""
        self.requested = False
        self.running = False
        self.paused = False
        self.generation = 0
        self.due = 0
        stored = state.mail_subscription()
        self.config = {**MAIL_DEFAULTS, **stored.get("config", {})}
        self.cursor = stored.get("cursor", {})
        self.status = {**STATUS_DEFAULTS, **stored.get("status", {})}

    def _save(self):
        self.state.save_mail_subscription({"config": self.config, "status": self.status, "cursor": self.cursor})

    def _password(self):
        name = self.config["password_env"]
        return (os.environ.get(name, "") if name else "") or self.password

    def settings(self):
        with self.lock:
            return {
                **self.config,
                "password_configured": bool(self._password()),
                "status": {**self.status, "running": self.running or self.requested},
            }

    def configure(self, changes):
        supplied = changes.get("password", "")
        clear = changes.get("clear_password", False)
        if (not isinstance(supplied, str) or len(supplied) > 4096
                or any(ord(character) < 32 or ord(character) == 127 for character in supplied)
                or not isinstance(clear, bool)):
            raise ValueError("邮箱授权码设置无效。")
        with self.lock:
            settings = validate_settings({**self.config, **{key: val for key, val in changes.items() if key in MAIL_DEFAULTS}})
            account_changed = any(settings[key] != self.config[key] for key in ACCOUNT_SETTINGS)
            filters_changed = any(settings[key] != self.config[key] for key in SCAN_SETTINGS)
            if clear or account_changed:
                self.password = ""
            if supplied and not clear:
                self.password = supplied
            if filters_changed:
                self.cursor = {}
                self.status = STATUS_DEFAULTS.copy()
            self.config = settings
            self.generation += 1
            self.requested = False
            self.due = 0
            self._save()
            self.wake.set()
            return self.settings()

    def _connection(self):
        password = self._password()
        if not self.config["host"] or not self.config["username"]:
            raise ValueError("请先保存 IMAP 服务器和邮箱账号。")
        if not password:
            raise ValueError("未找到邮箱授权码，请设置授权码环境变量或临时输入授权码。")
        if len(password) > 4096 or any(ord(character) < 32 or ord(character) == 127 for character in password):
            raise ValueError("邮箱授权码格式无效。")
        return self.config.copy(), password

    def test(self):
        with self.lock:
            settings, password = self._connection()
        with MailSource(settings, password):
            pass
        return {"message": "已用只读模式打开邮件文件夹。"}

    def sync(self):
        with self.lock:
            self._connection()
            self.requested = True
            self.wake.set()
            return {"message": "邮箱同步已排队。", "status": self.settings()["status"]}

    def start(self):
        self.stop.clear()
        self.worker = Thread(target=self._run, name="reviewdesk-mail", daemon=True)
        self.worker.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.worker:
            self.worker.join(timeout=2)

    def _run(self):
        while not self.stop.is_set():
            self.wake.clear()
            with self.lock:
                if self.stop.is_set():
                    return
                timed = self.config["enabled"] and not self.paused
                delay = max(0, self.due - monotonic()) if timed else None
                should_scan = not self.paused and (self.requested or (timed and delay == 0))
                if should_scan:
                    self.requested = False
                    self.running = True
                    generation = self.generation
                    self.due = monotonic() + self.config["poll_minutes"] * 60
            if should_scan:
                self._scan(generation)
            else:
                self.wake.wait(delay)

    def _active(self, generation):
        return not self.stop.is_set() and self.generation == generation

    def _scan(self, generation):
        counts = {"last_imported": 0, "last_downloaded": 0, "last_scanned": 0, "has_more": False}
        downloads = []
        error = ""
        try:
            with self.lock:
                if not self._active(generation):
                    return
                self.status.update(last_checked_at=now(), last_error="", **counts)
                settings, password = self._connection()
                cursor = self.cursor.copy()
            with MailSource(settings, password) as source:
                scan = source.scan(cursor.get("uidvalidity", ""), cursor.get("last_uid", 0))
            with self.lock:
                if not self._active(generation):
                    return
                if scan.uidvalidity != cursor.get("uidvalidity"):
                    self.cursor = {"uidvalidity": scan.uidvalidity, "last_uid": 0}
            for item in scan.messages:
                with self.lock:
                    if not self._active(generation):
                        return
                    if item.notice:
                        identity = item.message_id.strip() or "\0".join((
                            settings["host"], str(settings["port"]), settings["username"], settings["folder"],
                            scan.uidvalidity, str(item.uid),
                        ))
                        digest = sha256(identity.encode("utf-8")).hexdigest()
                        outcome, manuscript_id = self.library.import_mail(digest, item.fields, item.review_links)
                        counts["last_imported"] += outcome in {"created", "updated"}
                        if manuscript_id and settings["auto_download_pdf"] and item.pdf_url:
                            downloads.append((manuscript_id, item.pdf_url))
                    counts["last_scanned"] += 1
                    self.cursor = {"uidvalidity": scan.uidvalidity, "last_uid": item.uid}
                    self._save()
            for manuscript_id, url in downloads:
                with self.lock:
                    if not self._active(generation):
                        return
                counts["last_downloaded"] += self._download(generation, manuscript_id, url, settings["download_hosts"])
            counts["has_more"] = scan.has_more
            error = scan.error
        except (MailSourceError, ValueError) as exc:
            error = str(exc)
        except Exception:
            LOG.error("Mail subscription could not record this synchronization.")
            error = "邮箱同步未完成，未处理的邮件会在下次重试。"
        finally:
            with self.lock:
                self.running = False
                if self._active(generation):
                    self.status.update(last_error=error, **counts)
                    if not error:
                        self.status["last_success_at"] = now()
                        if counts["has_more"]:
                            self.due = monotonic() + 1
                    try:
                        self._save()
                    except Exception:
                        LOG.error("Mail subscription could not save its status.")

    def _download(self, generation, manuscript_id, url, hosts):
        def attach(name, body):
            with self.lock:
                return self._active(generation) and self.library.add_mail_pdf(manuscript_id, name, body)

        try:
            if self.library.mail_pdf_needed(manuscript_id) and (pdf := download_pdf(url, hosts)):
                return self.pdf_call(attach, *pdf)
        except (KeyError, OSError, RuntimeError, ValueError):
            LOG.warning("A manuscript PDF could not be saved from a review notice.")
        return False
