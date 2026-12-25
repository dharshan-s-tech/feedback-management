"""Removes what mail programs add to a message: the quoted earlier emails and the signature."""
from __future__ import annotations
import re

# Where the quoted earlier message starts. "On <date>, <name> wrote:" may be wrapped over two lines.
_QUOTE_START = re.compile(
    r"^(?:On\b[^\n]{5,200}(?:\n[^\n]{1,200})?\bwrote:[ \t]*$"
    r"|-{2,}[ \t]*(?:Original|Forwarded) Message[ \t]*-{2,}[ \t]*$"
    r"|_{10,}[ \t]*\n+From:"
    r"|From:[^\n]+\n(?:Sent|Date|To):)",
    re.IGNORECASE | re.MULTILINE,
)
_SIGNATURE = re.compile(r"^--[ \t]*$", re.MULTILINE)
_MAX_SIGNATURE_LINES = 15
_SENT_FROM = re.compile(r"\n[ \t]*(?:Sent from my|Get Outlook for) [^\n]{1,80}\s*\Z", re.IGNORECASE)


def _is_quoted(line: str) -> bool:
    return line.lstrip().startswith(">")


def strip_signature(text: str) -> str:
    text = text.replace("\r\n", "\n")
    for match in _SIGNATURE.finditer(text):
        if text[match.end():].strip().count("\n") < _MAX_SIGNATURE_LINES:
            text = text[: match.start()]
            break
    return _SENT_FROM.sub("", text).strip()


def strip_reply(text: str) -> str:
    """Keeps what the sender wrote, also when the answers stand between quoted lines."""
    text = text.replace("\r\n", "\n")
    kept = text
    start = _QUOTE_START.search(text)
    if start:
        rest = text[start.end():]
        # Lines without ">" after a quote are answers. Without any ">" everything below is the old email.
        kept = text[: start.start()] + (rest if any(map(_is_quoted, rest.split("\n"))) else "")
    kept = "\n".join(line for line in kept.split("\n") if not _is_quoted(line))
    kept = re.sub(r"\n{3,}", "\n\n", strip_signature(kept))
    return kept or text.strip()  # e.g. a forwarded mail without a comment
