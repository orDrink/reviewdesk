"""Read review notices from IMAP without changing the mailbox."""

import base64
import binascii
import imaplib
import ipaddress
import quopri
import re
import ssl
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from email import policy
from email.errors import MessageError
from email.parser import BytesHeaderParser
from itertools import chain, islice
from time import monotonic
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, NavigableString, Tag

from .mail_download import (EDITORIAL_MANAGER, _unsafe_action, is_manuscript_download_label, resolve_manuscript_url,
                            resolve_review_link)
from .storage_imports import (DATE_TOKENS, REPLY_DUE, REVIEW_DUE, _date_after_marker, _html_content,
                              decode_text, extract_metadata, measured_date, neat_text)
from .workflow import _sanitize_notice


MAIL_DEFAULTS = {
    "enabled": False,
    "host": "",
    "port": 993,
    "username": "",
    "folder": "INBOX",
    "password_env": "REVIEWDESK_IMAP_PASSWORD",
    "poll_minutes": 15,
    "lookback_days": 7,
    "sender_filters": [],
    "subject_keywords": [],
    "auto_download_pdf": True,
    "download_hosts": [],
}
BATCH_SIZE = 30
CONNECTION_TIMEOUT = 8
SCAN_SECONDS = 20
HEADER_BYTES = 16_384
BODY_BYTES = 262_144
MAX_UID = 2**32 - 1
MONTH_NAMES = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
HEADER_FIELDS = "HEADER.FIELDS (FROM SUBJECT MESSAGE-ID DATE)"
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
DOMAIN = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.I)
TOKEN = re.compile(rb'\s*(?:"((?:\\.|[^"\\])*)"|([()])|([^\s()"]+))', re.S)
REVIEW_SUBJECT = re.compile(
    r"\b(?:invitation|request|invited|agreed)\s+(?:for\s+you\s+)?to\s+(?:(?:peer[- ]?)?review|referee)\b|"
    r"\b(?:peer[- ]?)?review(?:er)?\s+(?:invitation|request|reminder|assignment|(?:due\s+)?deadline|due(?:\s+date)?)\b|"
    r"\b(?:reminder|please)\b.{0,60}\b(?:submit|complete|return|awaiting)\b.{0,55}\b(?:your\s+)?review\b|"
    r"\b(?:reminder|overdue)\b.{0,65}\b(?:peer[- ]review|review\s+(?:of|for|due))\b|"
    r"(?:审稿|评审|评阅|审阅)(?:员|人|专家)?[\s：:-]*(?:邀请|邀约|提醒|任务|截止|期限|到期)|"
    r"(?:邀请您|邀请|催促|提醒)\s*(?:担任|完成|提交|进行|参与)?\s*(?:本刊|本次)?\s*(?:审稿|评审|评阅|审阅)|催审",
    re.I,
)
NON_INVITATION = re.compile(
    r"^(?:re|aw|sv)\s*:|\b(?:thank\s+you\s+for\s+(?:your\s+)?review(?:ing)?|"
    r"review\s+(?:submitted|completed|received)|reviewer\s+certificate|"
    r"invitation\s+(?:withdrawn|cancelled|canceled|declined))\b|审稿(?:完成|已收到|证明|邀请撤回)",
    re.I,
)
QUOTE_START = re.compile(
    r"^[ \t]*(?:-{2,}\s*(?:original message|forwarded message|原始邮件)\s*-{2,}|"
    r"on .{1,250}\bwrote\s*:|在.{1,100}(?:写道|写信)\s*[:：])\s*$",
    re.I | re.M,
)
HTTPS_LINK = re.compile(r"https://[^\s<>\"'`，。；）]+", re.I)
MARKDOWN_LINK = re.compile(r"\[([^\]\r\n]{1,150})\]\(\s*<?(https://[^<>\s]+?)>?\s*\)", re.I)
GENERIC_LINK = re.compile(
    r"^(?:(?:please\s+)?click(?:\s+here)?|here|this\s+link|open|view|download|(?:点击)?(?:这里|此处)|链接|查看|下载)[\s.。:：]*$",
    re.I,
)
DOWNLOAD_LABEL = re.compile(r"\bdownload\b|下载", re.I)
PORTAL_LABEL = re.compile(
    r"\b(?:Editorial Manager|ScholarOne(?: Manuscripts)?|Manuscript Central)\b|"
    r"\b(?:(?:peer[- ]?)?review(?:er|ing)?|editorial|submission|manuscript)\s+"
    r"(?:system|portal|platform|dash(?:board)?|cent(?:er|re)|website|log[ -]?in)\b|"
    r"(?:审稿|评审|评阅|投稿|编辑)(?:员|人|管理)?(?:系统|平台|网站|中心|入口|后台)",
    re.I,
)
MAX_LINK_CANDIDATES = 50
REVIEW_PORTAL_DOMAINS = (EDITORIAL_MANAGER, "manuscriptcentral.com")
QUOTED_HTML = "blockquote, .gmail_quote, .yahoo_quoted, .protonmail_quote"
REPLY_DIVIDERS = "#divRplyFwdMsg, #appendonsend, .moz-cite-prefix"


class MailSourceError(ValueError):
    """A safe, user-facing mailbox error without server response details."""


@dataclass
class MailItem:
    uid: int
    notice: str = ""
    message_id: str = ""
    fields: dict | None = None
    pdf_url: str = ""
    review_links: list[dict[str, str]] = field(default_factory=list)


@dataclass
class MailScan:
    uidvalidity: str
    messages: list[MailItem]
    has_more: bool
    error: str = ""


def _text(value, length, label):
    if not isinstance(value, str) or len(value) > length or CONTROL.search(value):
        raise MailSourceError(f"{label}格式无效。")
    return value.strip()


def _integer(value, minimum, maximum, label):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 6:
        value = int(value)
    if type(value) is not int or not minimum <= value <= maximum:
        raise MailSourceError(f"{label}须在 {minimum} 至 {maximum} 之间。")
    return value


def _filters(value, label):
    if isinstance(value, str):
        value = [part.strip() for part in re.split(r"[\n\r,，;；]+", value) if part.strip()]
    if not isinstance(value, list) or len(value) > 30:
        raise MailSourceError(f"{label}最多填写 30 项。")
    return list(dict.fromkeys(filter(None, (_text(part, 254, label) for part in value))))


def validate_settings(settings):
    values = {**MAIL_DEFAULTS, **settings}
    enabled = values["enabled"]
    auto_download = values["auto_download_pdf"]
    if type(enabled) is not bool or type(auto_download) is not bool:
        raise MailSourceError("邮箱订阅开关格式无效。")
    host = _text(values["host"], 253, "IMAP 服务器").rstrip(".")
    if host:
        try:
            host = str(ipaddress.ip_address(host))
        except ValueError:
            try:
                host = host.encode("idna").decode("ascii").lower()
            except UnicodeError:
                raise MailSourceError("请填写 IMAP 服务器域名或 IP 地址。") from None
            if not DOMAIN.fullmatch(host):
                raise MailSourceError("请填写 IMAP 服务器域名或 IP 地址。")
    username = _text(values["username"], 254, "邮箱账号")
    if enabled and (not host or not username):
        raise MailSourceError("启用邮箱订阅需要填写 IMAP 服务器和邮箱账号。")
    folder = _text(values["folder"], 255, "邮件文件夹") or MAIL_DEFAULTS["folder"]
    env = _text(values["password_env"], 128, "邮箱口令环境变量")
    if env and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", env):
        raise MailSourceError("邮箱口令环境变量名只能使用英文字母、数字和下划线，并以字母或下划线开头。")
    senders = []
    for sender in _filters(values["sender_filters"], "发件人过滤规则"):
        sender = sender.casefold().removeprefix("@")
        local, sep, domain = sender.rpartition("@")
        try:
            domain = domain.encode("idna").decode("ascii")
        except UnicodeError:
            raise MailSourceError("发件人过滤须填写邮箱地址或域名。") from None
        if not DOMAIN.fullmatch(domain) or "." not in domain or (sep and not re.fullmatch(r"[^@\s<>]+", local)):
            raise MailSourceError("发件人过滤须填写邮箱地址或域名。")
        senders.append(local + sep + domain)
    download_hosts = []
    for rule in _filters(values["download_hosts"], "下载域名"):
        try:
            domain = rule.rstrip(".").encode("idna").decode("ascii").lower()
        except UnicodeError:
            domain = ""
        if not DOMAIN.fullmatch(domain) or "." not in domain or domain.rsplit(".", 1)[-1].isdigit():
            raise MailSourceError("下载域名仅填写期刊网站的域名，无需填写协议、路径或 IP 地址。")
        download_hosts.append(domain)
    return {
        "enabled": enabled,
        "host": host,
        "port": _integer(values["port"], 1, 65535, "IMAP 端口"),
        "username": username,
        "folder": folder,
        "password_env": env,
        "poll_minutes": _integer(values["poll_minutes"], 1, 1440, "轮询间隔"),
        "lookback_days": _integer(values["lookback_days"], 1, 90, "首次回溯天数"),
        "sender_filters": list(dict.fromkeys(senders)),
        "subject_keywords": _filters(values["subject_keywords"], "主题关键词"),
        "auto_download_pdf": auto_download,
        "download_hosts": list(dict.fromkeys(download_hosts)),
    }


def _imap_quote(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _imap_folder(folder):
    """Encode non-ASCII mailbox names as IMAP modified UTF-7."""
    parts = re.findall(r"[\x20-\x7e]+|[^\x20-\x7e]+", folder)
    encoded = [part.replace("&", "&-") if part.isascii() else
               "&" + base64.b64encode(part.encode("utf-16-be")).decode().rstrip("=").replace("/", ",") + "-"
               for part in parts]
    return _imap_quote("".join(encoded))


def _subject_key(text):
    return neat_text(unicodedata.normalize("NFKC", text)).casefold()


def _candidate(headers, settings):
    subject = neat_text(headers.get("Subject"))[:500]
    address_list = getattr(headers.get("From"), "addresses", ())
    if not subject or len(address_list) != 1 or not address_list[0].domain:
        return False
    address = address_list[0]
    try:
        domain = address.domain.encode("idna").decode("ascii").casefold()
    except UnicodeError:
        return False
    full_address = address.username.casefold() + "@" + domain
    if not DOMAIN.fullmatch(domain) or settings["sender_filters"] and not any(
        (full_address == rule) if "@" in rule else (domain == rule or domain.endswith("." + rule))
        for rule in settings["sender_filters"]
    ):
        return False
    keywords = settings["subject_keywords"]
    if keywords:
        normalized = _subject_key(subject)
        return any(_subject_key(keyword) in normalized for keyword in keywords)
    return bool(REVIEW_SUBJECT.search(subject) and not NON_INVITATION.search(subject))


def _unquoted(text):
    top = QUOTE_START.split(text, maxsplit=1)[0]
    return "\n".join(line for line in top.splitlines() if not line.lstrip().startswith(">")).replace("\x00", "").strip()


def _reply_due_date(text):
    dates = set()
    lines = text.splitlines()
    for index, line in enumerate(lines):
        replies = list(REPLY_DUE.finditer(line))
        reviews = list(REVIEW_DUE.finditer(line))
        for reply in replies:
            boundary = min((marker.start() for marker in (*replies, *reviews) if marker.start() >= reply.end()),
                           default=len(line))
            candidate = _date_after_marker(line[reply.end():boundary][:130], lines, index)
            normalized = unicodedata.normalize("NFKC", candidate)
            dates.update(value for token in DATE_TOKENS.finditer(normalized) if (value := measured_date(token.group())))
    return next(iter(dates)) if len(dates) == 1 else ""


def _notice(uid, headers, text):
    text = _unquoted(text)[:49_000]
    notice = "\n".join(f"{label}: {neat_text(headers.get(label))[:500]}"
                       for label in ("Subject", "Date") if headers.get(label))
    notice = _sanitize_notice(notice + "\n\n" + text)
    fields = extract_metadata(notice, invitation=True)
    if reply_due := _reply_due_date(notice):
        fields["reply_due_date"] = reply_due
    reference = fields.get("manuscript_number", "")
    reference_valid = bool(re.fullmatch(r"[\w./-]{3,100}", reference) and any(c.isdigit() for c in reference))
    if not reference_valid:
        fields.pop("manuscript_number", None)
    if not reference_valid and not (fields.get("title") and fields.get("due_date")):
        return None
    message_id = neat_text(headers.get("Message-ID"))
    if not re.fullmatch(r"<[^<>\s]{1,250}@[^<>\s]{1,250}>", message_id):
        message_id = ""
    return MailItem(uid, notice, message_id, fields)


def _bodystructure(response):
    parts = []
    for item in response:
        if isinstance(item, tuple):
            head, literal = item
            head = re.sub(rb"\{\d+\+?\}$", b"", head)
            escaped = literal.replace(b"\\", b"\\\\").replace(b'"', b'\\"')
            parts.append(head + b'"' + escaped + b'"')
        elif isinstance(item, bytes):
            parts.append(item)
    raw = b" ".join(parts)
    start = re.search(rb"\bBODYSTRUCTURE\s+(?=\()", raw, re.I)
    if not start or len(raw) > BODY_BYTES:
        return None
    stack = []
    for quoted, punctuation, atom in TOKEN.findall(raw[start.end():]):
        if punctuation == b"(":
            if len(stack) >= 32:
                return None
            stack.append([])
        elif punctuation == b")":
            value = stack.pop()
            if not stack:
                return value
            stack[-1].append(value)
        else:
            stack[-1].append(re.sub(rb"\\(.)", rb"\1", quoted) if not atom else atom)
    return None


def _param(parameters, key):
    if isinstance(parameters, list):
        for name, value in zip(parameters[::2], parameters[1::2]):
            if isinstance(name, bytes) and name.upper() == key and isinstance(value, bytes):
                return value.decode("ascii", errors="replace")
    return ""


def _attachment(disposition):
    return bool(isinstance(disposition, list) and disposition and isinstance(disposition[0], bytes) and
                (disposition[0].upper() == b"ATTACHMENT" or _param(disposition[-1], b"FILENAME")))


def _text_parts(structure, section=""):
    if not structure:
        return
    if isinstance(structure[0], list):
        children = []
        for child in structure:
            if not isinstance(child, list):
                break
            children.append(child)
        tail = structure[len(children):]
        if tail and isinstance(tail[0], bytes) and tail[0].upper() not in {b"ENCRYPTED", b"REPORT"} and not _attachment(tail[2] if len(tail) > 2 else None):
            for index, child in enumerate(children, 1):
                yield from _text_parts(child, f"{section}.{index}" if section else str(index))
        return
    if len(structure) < 8 or not all(isinstance(structure[i], bytes) for i in (0, 1, 5, 6)):
        return
    media_type, subtype = structure[0].upper(), structure[1].upper()
    disposition = structure[9] if len(structure) > 9 else None
    if (media_type == b"TEXT" and subtype in {b"PLAIN", b"HTML"} and structure[6].isdigit()
            and structure[6].lstrip(b"0") and not _attachment(disposition) and not _param(structure[2], b"NAME")):
        yield section or "1", subtype, structure[5].upper(), _param(structure[2], b"CHARSET")


def _decode_body(raw, encoding, charset):
    if encoding == b"BASE64":
        data = re.sub(rb"\s+", b"", raw)
        if len(data) % 4 == 1 and len(raw) == BODY_BYTES:
            data = data[:-1]
        try:
            raw = base64.b64decode(data + b"=" * (-len(data) % 4))
        except binascii.Error:
            return ""
    elif encoding == b"QUOTED-PRINTABLE":
        raw = quopri.decodestring(raw)
    elif encoding not in {b"7BIT", b"8BIT", b"BINARY"}:
        return ""
    try:
        text = raw.decode(charset) if charset else decode_text(raw)
    except (UnicodeError, LookupError):
        text = decode_text(raw)
    return text


def _is_portal_label(label):
    return bool(len(label) <= 240 and PORTAL_LABEL.search(label) and not _unsafe_action(label, allow_sign_in=True))


def _is_review_link_label(label):
    return is_manuscript_download_label(label) or _is_portal_label(label)


def _known_portal_host(host):
    return bool(host and any(host == domain or host.endswith("." + domain) for domain in REVIEW_PORTAL_DOMAINS))


def _is_bare_portal(href):
    try:
        parts = urlsplit(href)
    except ValueError:
        return False
    slug = parts.path.strip("/").casefold()
    return bool(parts.scheme == "https" and _known_portal_host(parts.hostname) and not parts.query
                and re.fullmatch(r"[a-z0-9_-]{0,40}", slug)
                and slug not in {"about", "contact", "help", "policy", "privacy", "support"})


def _html_links(soup):
    for anchor in soup.descendants:
        if isinstance(anchor, NavigableString) and QUOTE_START.fullmatch(str(anchor).strip()):
            break
        if not isinstance(anchor, Tag) or anchor.name != "a" or not anchor.has_attr("href"):
            continue
        label = neat_text(anchor.get_text(" ", strip=True) or anchor.get("aria-label") or anchor.get("title"))
        href = str(anchor["href"])
        if _is_review_link_label(label):
            yield label, href
        elif not label or GENERIC_LINK.fullmatch(label) or label.startswith("https://"):
            container = anchor.find_parent(["p", "li", "td", "div"])
            if container and len(container.find_all("a", limit=2)) == 1:
                context = neat_text(container.get_text(" ", strip=True))
                if len(context) <= 200 and _is_review_link_label(context):
                    yield context, href
                    continue
            if _is_bare_portal(href):
                yield "", href


def _plain_links(text):
    previous = ""
    for line in _unquoted(text).splitlines():
        start = 0
        for match in MARKDOWN_LINK.finditer(line):
            label, href = match.groups()
            context = line[start:match.start()].strip() or (previous if start == 0 else "")
            start = match.end()
            if _is_review_link_label(label):
                yield label, href
            elif GENERIC_LINK.fullmatch(label) and _is_review_link_label(context):
                yield context, href
            elif GENERIC_LINK.fullmatch(label) and _is_bare_portal(href):
                yield "", href
        line = MARKDOWN_LINK.sub("", line).strip()
        start = 0
        for match in HTTPS_LINK.finditer(line):
            label = line[start:match.start()].strip(" \t:-–—·*：(") or (previous if start == 0 else "")
            start = match.end()
            href = match.group().rstrip(".,;]}")
            if href.endswith(")") and href.count(")") > href.count("("):
                href = href[:-1]
            if len(label) <= 200 and _is_review_link_label(label):
                yield label, href
            elif not label and _is_bare_portal(href):
                yield "", href
        if line:
            previous = "" if HTTPS_LINK.search(line) else line


def _best_link(links, hosts):
    picked, highest = "", 0
    for label, href in islice(links, MAX_LINK_CANDIDATES):
        if not is_manuscript_download_label(label):
            continue
        url = resolve_manuscript_url(href, hosts)
        if not url:
            continue
        score = 3 if urlsplit(url).path.lower().endswith(".pdf") else 2 if DOWNLOAD_LABEL.search(label) else 1
        if score > highest:
            picked, highest = url, score
        if highest == 3:
            break
    return picked, highest


def _body_and_candidates(body, subtype):
    links = ()
    if subtype == b"HTML":
        soup = BeautifulSoup(body, "html.parser")
        for element in soup.select(REPLY_DIVIDERS):
            for sibling in list(element.next_siblings):
                sibling.extract()
            element.decompose()
        for element in soup.select(QUOTED_HTML + ", script, style, template, [hidden], [aria-hidden=true]"):
            element.decompose()
        links = _html_links(soup)
        body = _html_content(str(soup))[0]
    return body, chain(links, _plain_links(body))


def _body_and_link(body, subtype, settings):
    body, links = _body_and_candidates(body, subtype)
    url, score = _best_link(links, settings["download_hosts"]) if settings["auto_download_pdf"] else ("", 0)
    return body, url, score


def validate_review_link(url, *, kind="submission"):
    """Revalidate a previously recognized browser link without accessing it."""
    if kind not in {"pdf", "submission", "portal"}:
        return None
    return resolve_review_link(url, portal=(kind == "portal"))


def _review_links(candidates, trusted_hosts):
    found = {}
    for label, href in candidates:
        manuscript = is_manuscript_download_label(label)
        kind = "submission" if manuscript else "portal"
        url = validate_review_link(href, kind=kind)
        if not url:
            continue
        if manuscript and (urlsplit(url).path.lower().endswith(".pdf") or DOWNLOAD_LABEL.search(label)):
            kind = "pdf"
        host = urlsplit(url).hostname
        rank = _known_portal_host(host) or host in trusted_hosts
        if kind not in found or rank > found[kind][0]:
            found[kind] = (rank, url)
    return [{"kind": kind, "url": found[kind][1]} for kind in ("pdf", "submission", "portal") if kind in found]


def extract_review_links(text, *, subtype=b"PLAIN", trusted_hosts=()):
    """Extract the best download, submission and portal links from a notice."""
    _, candidates = _body_and_candidates(text[:BODY_BYTES], subtype)
    return _review_links(islice(candidates, MAX_LINK_CANDIDATES), trusted_hosts)


class MailSource:
    def __init__(self, settings, password):
        self.settings = validate_settings(settings)
        self.password = password
        self.connection = None
        self.uidvalidity = ""

    def __enter__(self):
        if not self.settings["host"] or not self.settings["username"]:
            raise MailSourceError("请先填写 IMAP 服务器和邮箱账号。")
        if not isinstance(self.password, str) or not self.password or len(self.password) > 4096 or CONTROL.search(self.password):
            raise MailSourceError("请从环境变量或设置提供有效的邮箱客户端授权码。")
        try:
            self.connection = imaplib.IMAP4_SSL(self.settings["host"], self.settings["port"],
                                                ssl_context=ssl.create_default_context(),
                                                timeout=CONNECTION_TIMEOUT)
        except ssl.SSLCertVerificationError:
            raise MailSourceError("无法验证 IMAP 服务器的 TLS 证书。") from None
        except (imaplib.IMAP4.error, OSError):
            raise MailSourceError("连接 IMAP 服务器失败，请检查地址、端口和网络。") from None
        try:
            self.connection.login(_imap_quote(self.settings["username"]), self.password)
        except (imaplib.IMAP4.error, OSError, UnicodeError):
            self._disconnect()
            raise MailSourceError("IMAP 登录失败，请检查账号、客户端授权码和邮箱的 IMAP 设置。") from None
        try:
            status, _ = self.connection.select(_imap_folder(self.settings["folder"]), readonly=True)
            if status != "OK":
                raise MailSourceError("无法只读打开邮件文件夹，请检查文件夹名称。")
            _, values = self.connection.response("UIDVALIDITY")
            value = next((value for value in values if isinstance(value, bytes) and value.isdigit()), b"")
            if not value or not 0 < int(value) <= MAX_UID:
                raise MailSourceError("IMAP 服务器未返回有效的邮件标识。")
            self.uidvalidity = value.decode("ascii")
        except MailSourceError:
            self._disconnect()
            raise
        except (imaplib.IMAP4.error, OSError, UnicodeError):
            self._disconnect()
            raise MailSourceError("无法只读打开邮件文件夹，请检查文件夹名称。") from None
        return self

    def __exit__(self, *_exc):
        self._disconnect()

    def _disconnect(self):
        connection, self.connection = self.connection, None
        if connection is not None:
            try:
                connection.logout()
            except (imaplib.IMAP4.error, OSError):
                try:
                    connection.shutdown()
                except OSError:
                    pass

    def _uid(self, command, *args):
        try:
            status, data = self.connection.uid(command, *args)
        except (imaplib.IMAP4.error, OSError):
            raise MailSourceError("读取 IMAP 邮箱失败。请检查邮箱及网络后重试。") from None
        if status != "OK":
            raise MailSourceError("IMAP 服务器拒绝读取邮箱。请检查读取权限。")
        return data

    def _section(self, uid, section, limit):
        data = self._uid("FETCH", str(uid), f"(BODY.PEEK[{section}]<0.{limit}>)")
        prefix = (b"BODY[HEADER.FIELDS " if section == HEADER_FIELDS
                  else f"BODY[{section}]".encode("ascii"))
        for item in data:
            if isinstance(item, tuple) and prefix in item[0].upper():
                return item[1][:limit]
        return b""

    def _read(self, uid):
        raw = self._section(uid, HEADER_FIELDS, HEADER_BYTES)
        if not raw:
            return MailItem(uid)
        try:
            headers = BytesHeaderParser(policy=policy.default).parsebytes(raw)
            if not _candidate(headers, self.settings):
                return MailItem(uid)
        except (IndexError, ValueError, MessageError):
            return MailItem(uid)
        structure = _bodystructure(self._uid("FETCH", str(uid), "(BODYSTRUCTURE)"))
        parts = sorted(_text_parts(structure), key=lambda part: part[1] != b"PLAIN")
        matched, download, best_score = None, "", 0
        candidates = []
        for section, subtype, encoding, charset in parts[:2]:
            raw = self._section(uid, section, BODY_BYTES)
            if not raw:
                continue
            try:
                text, links = _body_and_candidates(_decode_body(raw, encoding, charset), subtype)
                part_links = list(islice(links, MAX_LINK_CANDIDATES))
                candidates.extend(part_links)
                if self.settings["auto_download_pdf"] and best_score < 3:
                    url, score = _best_link(part_links, self.settings["download_hosts"])
                    if score > best_score:
                        download, best_score = url, score
                if (message := _notice(uid, headers, text)) is not None:
                    if matched is None:
                        matched = message
                    else:
                        matched.fields = {**message.fields, **matched.fields}
            except (IndexError, ValueError, MessageError, RecursionError):
                continue
        if matched is not None:
            matched.pdf_url = download
            matched.review_links = _review_links(candidates, self.settings["download_hosts"])
            return matched
        return MailItem(uid)

    def scan(self, previous_uidvalidity="", last_uid=0):
        started = monotonic()
        cursor = last_uid if previous_uidvalidity == self.uidvalidity else 0
        if cursor >= MAX_UID:
            return MailScan(self.uidvalidity, [], False)
        criteria = ("UID", f"{cursor + 1}:{MAX_UID}")
        if not cursor:
            since = date.today() - timedelta(days=self.settings["lookback_days"] - 1)
            criteria += ("SINCE", f"{since.day:02d}-{MONTH_NAMES[since.month - 1]}-{since.year}")
        data = self._uid("SEARCH", None, *criteria)
        uids = sorted({number for part in data if isinstance(part, bytes) for token in part.split()
                       if len(token) <= 10 and token.isdigit() and cursor < (number := int(token)) <= MAX_UID})
        messages = []
        for uid in uids[:BATCH_SIZE]:
            if messages and monotonic() - started >= SCAN_SECONDS:
                break
            try:
                messages.append(self._read(uid))
            except MailSourceError as error:
                if not messages:
                    raise
                return MailScan(self.uidvalidity, messages, True, str(error))
        return MailScan(self.uidvalidity, messages, len(messages) < len(uids))
