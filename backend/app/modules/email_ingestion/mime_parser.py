"""Reduces a raw RFC 5322 message to the fields the ingestion needs."""
from __future__ import annotations
import hashlib
import re
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr
from html.parser import HTMLParser
from typing import List

from app.modules.email_ingestion.service import MAX_BODY, MAX_MESSAGE_ID, InboundEmail, InboundFile
from app.modules.email_ingestion.thread_tracker import parse_ticket_token

_RECIPIENT_HEADERS = ("Delivered-To", "X-Original-To", "Envelope-To", "To", "Cc")
_LOOP_HEADERS = ("Auto-Submitted", "X-Opsdesk-Application", "X-Auto-Response-Suppress", "Return-Path", "Precedence", "X-Autoreply", "X-Autorespond")
_SENDER_HEADERS = ("Authentication-Results",)
_MIN_INLINE_IMAGE_BYTES = 10 * 1024  # smaller pictures in the text are logos and tracking pixels


class _TextExtractor(HTMLParser):
    _HIDDEN = {"script", "style", "head", "title"}
    _BREAKS = {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "blockquote"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._hidden = 0

    def handle_starttag(self, tag, attrs) -> None:
        self._hidden += tag in self._HIDDEN
        if tag in self._BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag) -> None:
        if tag in self._HIDDEN and self._hidden:
            self._hidden -= 1
        if tag in ("p", "div"):
            self.parts.append("\n")

    def handle_data(self, data) -> None:
        if not self._hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    lines = (line.strip() for line in "".join(parser.parts).split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _content(part: EmailMessage) -> str:
    try:
        return str(part.get_content())
    except (LookupError, ValueError):  # unknown or wrong character set
        payload = part.get_payload(decode=True)
        return payload.decode("utf-8", "replace") if isinstance(payload, bytes) else ""


def _files(msg: EmailMessage) -> List[InboundFile]:
    """The attachments, and the larger pictures that were pasted into the text."""
    attached = list(msg.iter_attachments()) if msg.is_multipart() else []
    pasted = [p for p in msg.walk() if p.get_content_maintype() == "image" and not any(p is a for a in attached)]
    files = []
    for part in attached + pasted:
        if part.get_content_maintype() == "multipart":
            continue
        content = part.get_payload(decode=True)
        content = content if isinstance(content, bytes) else b""
        if any(part is p for p in pasted) and len(content) < _MIN_INLINE_IMAGE_BYTES:
            continue
        name = part.get_filename() or f"{part.get_content_maintype()}.{part.get_content_subtype()}"
        files.append(InboundFile(str(name)[:200], content))
    return files


def fallback_message_id(raw: bytes) -> str:
    """Stable for the same message, for mail without a usable Message-ID."""
    return f"sha256:{hashlib.sha256(raw).hexdigest()}"


def parse_message(raw: bytes, mailbox_address: str) -> InboundEmail:
    """Raises ValueError (or a parser error) for mail that cannot be understood."""
    msg = message_from_bytes(raw, policy=policy.default)
    assert isinstance(msg, EmailMessage)  # nosec B101 - guaranteed by the policy, narrows the type

    message_id = str(msg.get("Message-ID", "")).strip()
    if not message_id or len(message_id) > MAX_MESSAGE_ID:
        message_id = fallback_message_id(raw)

    # A reply token may be in any recipient header, depending on how the server delivers aliases
    recipients = [
        address
        for _, address in getaddresses([str(v) for name in _RECIPIENT_HEADERS for v in msg.get_all(name, [])])
        if len(address) <= 320
    ]
    recipient = next((a for a in recipients if parse_ticket_token(a)), mailbox_address)

    body_part = msg.get_body(preferencelist=("plain", "html"))
    text = _content(body_part) if body_part else ""
    if body_part and body_part.get_content_type() == "text/html":
        text = html_to_text(text)
    from_name, from_email = parseaddr(str(msg.get("From", "")))
    mail = InboundEmail(
        message_id=message_id,
        from_email=from_email,
        from_name=from_name[:500] or None,
        to_email=recipient,
        subject=str(msg.get("Subject", ""))[:2000],
        body_text=text.strip()[:MAX_BODY],
        headers={name: str(msg[name]) for name in _LOOP_HEADERS + _SENDER_HEADERS if msg[name] is not None},
    )
    mail.attach(_files(msg))
    return mail
