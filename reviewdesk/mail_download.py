"""Resolve and fetch explicitly identified manuscript links without browser state."""

import base64
from email.message import Message
from http.client import HTTPException, HTTPSConnection
import ipaddress
from queue import Empty, Queue
import re
import socket
import ssl
from threading import BoundedSemaphore, Thread, Timer
from time import monotonic
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

from bs4 import BeautifulSoup


MAX_URL_LENGTH = 16_384
MAX_PDF_BYTES = 40 * 1024**2
MAX_HTML_BYTES = 256 * 1024
DOWNLOAD_SECONDS = 18
SOCKET_SECONDS = 6
MAX_REDIRECTS = 5
REDIRECTS = {301, 302, 303, 307, 308}
GATEWAY = "gw.zju.edu.cn"
EDITORIAL_MANAGER = "editorialmanager.com"
DOMAIN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+")
CONTROLS = re.compile(r"[\x00-\x20\x7f\\]")
INVITATION_ACTION = re.compile(
    r"\b(?:accept|decline|disagree|agree|refuse|reject|unsubscribe|consent|respond|response|"
    r"confirm|reply|logout|log[ -]?out)(?![a-z])|"
    r"接受邀请|拒绝邀请|答复邀请|同意审稿|拒绝审稿",
    re.IGNORECASE,
)
AUTH_ACTION = re.compile(
    r"\b(?:login|log[ -]?in|signin|sign[ -]?in|sign[ -]?on|sso|"
    r"oauth2?|authenticate|authorize)(?![a-z])|登录|登陆",
    re.IGNORECASE,
)
OTHER_DOCUMENT = re.compile(
    r"\b(?:supplementary|supplemental|supporting information|author instructions|"
    r"decision letter|review(?:er)? (?:report|comments)|review(?:er)? guidelines)\b|"
    r"补充材料|审稿报告|审稿意见|投稿指南|决定信",
    re.IGNORECASE,
)
DOWNLOAD_LABEL = re.compile(
    r"\b(?:view|download|open|read|access)\b[\s/:&–-]*(?:(?:view|download)[\s/:&–-]*)?"
    r"(?:(?:the|submitted|attached|revised|full|main|original)\s+){0,3}(?:manuscript|submission|paper|pdf)\b|"
    r"(?:下载|查看|打开|阅读)(?:审稿)?(?:原稿|主稿|稿件|论文|全文|PDF)|(?:原稿|主稿|稿件|论文)(?:下载|PDF)",
    re.IGNORECASE,
)
SHORT_DOWNLOAD_LABEL = re.compile(
    r"(?:(?:main|original)\s+)?(?:(?:manuscript|submission|paper)\s+(?:file|pdf)|pdf)"
    r"(?:\s*\([^)]{1,32}\))?[\s.:：]*",
    re.IGNORECASE,
)
ACTION_PARAMS = {"action", "cmd", "do", "event", "mode", "op", "operation", "task", "type"}
INVITATION_PREFIX = re.compile(r"^(?:accept|declin|reject|refus|respond|reply|confirm|unsubscribe|logout)", re.IGNORECASE)
AUTH_PREFIX = re.compile(r"^(?:oauth|login|signin)", re.IGNORECASE)
DNS_SLOTS = BoundedSemaphore(2)
SPECIAL_IPV6 = tuple(map(ipaddress.ip_network, ("64:ff9b::/96", "64:ff9b:1::/48", "2001::/32", "2002::/16")))


def _unsafe_action(text, *, allow_sign_in=False):
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text).replace("_", " ")
    return bool(INVITATION_ACTION.search(words) or (not allow_sign_in and AUTH_ACTION.search(words)))


def is_manuscript_download_label(label):
    words = " ".join(label.split())
    return bool(
        words and len(words) <= 240 and not _unsafe_action(words) and not OTHER_DOCUMENT.search(words)
        and (DOWNLOAD_LABEL.search(words) or SHORT_DOWNLOAD_LABEL.fullmatch(words))
    )


def _gateway_destination(query):
    values = [
        value for pair in query.split("&")
        for key, _, value in [pair.partition("=")] if unquote(key).casefold() == "dest"
    ]
    if len(values) != 1:
        return ""
    payload = re.sub(r"[\r\n\t ]", "", unquote(values[0]))
    padded = payload + "=" * (-len(payload) % 4)
    return base64.b64decode(padded, altchars=b"-_", validate=True).decode("ascii")


def resolve_manuscript_url(url, additional_hosts=()):
    """Unwrap known mail redirects offline and return a permitted HTTPS URL."""
    return _resolve_url(url, additional_hosts)


def resolve_review_link(url, *, portal=False):
    """Normalize an HTTPS link that will be opened only by the user's browser."""
    return _resolve_url(url, (), manual=True, portal=portal)


def _unsafe_query(query, *, portal):
    for key, value in parse_qsl(query, max_num_fields=96):
        action = unquote(value).strip()
        if _unsafe_action(key, allow_sign_in=portal):
            return True
        if key.casefold() in ACTION_PARAMS and (
            _unsafe_action(action, allow_sign_in=portal) or INVITATION_PREFIX.match(action)
            or (not portal and AUTH_PREFIX.match(action))
        ):
            return True
    return False


def _resolve_url(url, additional_hosts, *, manual=False, portal=False):
    if not isinstance(url, str):
        return None
    extra = {host.strip().casefold() for host in additional_hosts}
    try:
        for _ in range(4):
            url = url.strip().replace(r"\&", "&")
            if len(url) > MAX_URL_LENGTH or not url.isascii() or CONTROLS.search(url):
                return None
            parts = urlsplit(url)
            host = parts.hostname or ""
            last_label = host.rsplit(".", 1)[-1]
            if (parts.scheme != "https" or not DOMAIN.fullmatch(host) or len(host) > 253
                    or last_label.isdigit() or re.fullmatch(r"0x[0-9a-f]*", last_label)):
                return None
            if parts.username is not None or parts.password is not None or parts.port not in {None, 443}:
                return None
            publisher = host == EDITORIAL_MANAGER or host.endswith("." + EDITORIAL_MANAGER)
            if host == GATEWAY:
                url = _gateway_destination(parts.query)
                continue
            if publisher and parts.path.upper().startswith("/CL0/"):
                url = unquote(parts.path.split("/", 3)[2])
                if not url.lower().startswith("https://"):
                    url = unquote(url)
                continue
            if (not manual and not publisher and host not in extra) or host == "track." + EDITORIAL_MANAGER:
                return None
            if manual and (last_label in {"local", "localhost", "internal", "lan", "home", "corp"} or host.endswith(".home.arpa")):
                return None
            path = unquote(unquote(parts.path))
            if (path.startswith("//") or CONTROLS.search(path.replace(" ", ""))
                    or _unsafe_action(path, allow_sign_in=portal)
                    or any(INVITATION_PREFIX.match(segment) for segment in path.split("/"))):
                return None
            if _unsafe_query(parts.query, portal=portal):
                return None
            fragment = parts.fragment if manual else ""
            if fragment:
                decoded = unquote(unquote(fragment))
                route = urlsplit(decoded)
                if (route.scheme or route.netloc or route.fragment or CONTROLS.search(decoded.replace(" ", ""))
                        or _unsafe_action(decoded, allow_sign_in=portal)
                        or any(INVITATION_PREFIX.match(segment) for segment in route.path.split("/"))
                        or _unsafe_query(route.query, portal=portal)):
                    return None
            return parts._replace(netloc=host, path=parts.path or "/", fragment=fragment).geturl()
    except (ValueError, UnicodeError):
        pass
    return None


def _remaining(deadline):
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def _resolve_into(host, result):
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
        result.put(addresses)
    except OSError:
        result.put(())
    finally:
        DNS_SLOTS.release()


def _public_addresses(host, deadline):
    # The platform resolver does not have a Python-level timeout. Bound the
    # wait and number of outstanding lookups even if its worker stalls.
    if not DNS_SLOTS.acquire(timeout=_remaining(deadline)):
        raise TimeoutError
    result = Queue(maxsize=1)
    worker = Thread(target=_resolve_into, args=(host, result), daemon=True)
    try:
        worker.start()
    except RuntimeError:
        DNS_SLOTS.release()
        raise
    try:
        addresses = result.get(timeout=min(SOCKET_SECONDS, _remaining(deadline)))
    except Empty as error:
        raise TimeoutError from error
    unique = []
    for family, _, _, _, sockaddr in addresses:
        ip = ipaddress.ip_address(sockaddr[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            return []
        if ip.version == 6 and (
            sockaddr[3] or ip.ipv4_mapped or ip.is_site_local or any(ip in block for block in SPECIAL_IPV6)
        ):
            return []
        address = (family, sockaddr)
        if address not in unique:
            unique.append(address)
    return unique


class _PinnedConnection(HTTPSConnection):
    def __init__(self, host, addresses, deadline):
        self.context = ssl.create_default_context()
        super().__init__(host, 443, context=self.context)
        self.addresses = addresses
        self.deadline = deadline
        self.transport = None

    def connect(self):
        for family, address in self.addresses:
            transport = socket.socket(family, socket.SOCK_STREAM)
            self.transport = transport
            try:
                transport.settimeout(min(SOCKET_SECONDS, _remaining(self.deadline)))
                transport.connect(address)
            except OSError:
                transport.close()
                continue
            try:
                # Connect directly to the vetted address while preserving
                # the publisher host for SNI and certificate verification.
                transport.settimeout(min(SOCKET_SECONDS, _remaining(self.deadline)))
                self.sock = self.transport = self.context.wrap_socket(transport, server_hostname=self.host)
                return
            except OSError:
                transport.close()
                raise
        raise OSError("Manuscript host unavailable")

    def abort(self):
        # HTTPResponse can own the socket once a close-delimited response
        # starts. Keep a reference so a slow stream cannot extend the deadline.
        if self.transport is not None:
            try:
                self.transport.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def _payload(response, prefix, maximum, deadline):
    length = response.headers.get("Content-Length", "")
    if length.isdecimal() and int(length) > maximum:
        return None
    body = bytearray(prefix)
    while len(body) <= maximum:
        _remaining(deadline)
        block = response.read1(min(64 * 1024, maximum + 1 - len(body)))
        if not block:
            return bytes(body) if not length.isdecimal() or len(body) == int(length) else None
        body.extend(block)
    return None


def _response_filename(value):
    message = Message()
    message["Content-Disposition"] = value
    name = message.get_filename() or ""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', "", name).strip(" .")
    return name if 4 < len(name) <= 160 and name.lower().endswith(".pdf") else "manuscript.pdf"


def _fetch(url, deadline):
    parts = urlsplit(url)
    addresses = _public_addresses(parts.hostname, deadline)
    if not addresses:
        return None
    connection = _PinnedConnection(parts.hostname, addresses, deadline)
    timer = Timer(_remaining(deadline), connection.abort)
    timer.daemon = True
    timer.start()
    try:
        target = parts.path + ("?" + parts.query if parts.query else "")
        connection.request("GET", target, headers={
            "Accept": "application/pdf, text/html;q=0.7", "Accept-Encoding": "identity",
            "Connection": "close", "User-Agent": "ReviewDesk PDF downloader",
        })
        with connection.getresponse() as response:
            if response.status in REDIRECTS:
                return "redirect", response.headers.get("Location", "")
            if response.status != 200 or response.headers.get("Content-Encoding", "identity").lower() != "identity":
                return None
            prefix = response.read(8)
            if re.fullmatch(rb"%PDF-[12]\.[0-9]", prefix):
                body = _payload(response, prefix, MAX_PDF_BYTES, deadline)
                if body and body[-1024:].rstrip(b" \t\r\n\f\x00").endswith(b"%%EOF"):
                    return "pdf", (_response_filename(response.headers.get("Content-Disposition", "")), body)
                return None
            if response.headers.get_content_type() in {"text/html", "application/xhtml+xml"}:
                body = _payload(response, prefix, MAX_HTML_BYTES, deadline)
                if body:
                    return "html", body
    finally:
        timer.cancel()
        connection.close()
    return None


def _landing_download(body, source, additional_hosts):
    page = BeautifulSoup(body, "html.parser")
    if page.select_one('input[type="password" i]'):
        return None
    links = {
        target for link in page.find_all("a", href=True)
        if is_manuscript_download_label(link.get_text(" ", strip=True) or link.get("aria-label", ""))
        and (target := resolve_manuscript_url(urljoin(source, link["href"]), additional_hosts))
    }
    # Only follow an unambiguous link to the document on a landing page.
    return next(iter(links)) if len(links) == 1 else None


def download_pdf(url, additional_hosts=()):
    """Return a verified PDF or allow the user to attach it manually."""
    url = resolve_manuscript_url(url, additional_hosts)
    deadline = monotonic() + DOWNLOAD_SECONDS
    visited = set()
    followed_landing = False
    redirects = 0
    try:
        while url and url not in visited:
            visited.add(url)
            response = _fetch(url, deadline)
            _remaining(deadline)
            if not response:
                return None
            kind, value = response
            if kind == "pdf":
                return value
            if kind == "redirect" and value and redirects < MAX_REDIRECTS:
                redirects += 1
                url = resolve_manuscript_url(urljoin(url, value), additional_hosts)
            elif kind == "html" and not followed_landing:
                followed_landing = True
                url = _landing_download(value, url, additional_hosts)
            else:
                return None
    except (OSError, HTTPException, ValueError, UnicodeError):
        return None
    return None
