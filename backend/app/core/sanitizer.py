from __future__ import annotations
import re
from dataclasses import dataclass
from typing import Annotated, List, Tuple

from pydantic import StringConstraints

# Pure regex credential/secret scrubbing for inbound emails (Zero AI).
SECRET_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("CREDENTIAL", re.compile(r"(?i)\b(password|passwd|passcode|api[_ -]?key|secret|token|authorization)\s*[:=]\s*[^\s,;]+")),
    ("BEARER_TOKEN", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+\-/]+=*")),
    ("OPENAI_KEY", re.compile(r"\bsk-[A-Za-z0-9]{16,}\b")),
    ("GITHUB_TOKEN", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b")),
    ("SLACK_TOKEN", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]+\b")),
    ("AWS_ACCESS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("CREDIT_CARD", re.compile(r"\b(?:4[0-9]{12}(?:[0-9]{3})?|5[1-5][0-9]{14}|3[47][0-9]{13})\b")),
    ("PRIVATE_KEY", re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----[\s\S]+?-----END (?:RSA |EC )?PRIVATE KEY-----")),
]


_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def spreadsheet_safe(value: object) -> str:
    """Neutralises formula injection and strips control characters Excel refuses to store."""
    cleaned = _CONTROL_CHARS.sub("", "" if value is None else str(value))
    if cleaned.lstrip()[:1] in ("=", "+", "-", "@") or cleaned[:1] in ("\t", "\r"):
        return "'" + cleaned
    return cleaned


def single_line(value: str, max_length: int) -> str:
    """Collapses line breaks and control characters, e.g. for email headers and subjects."""
    return re.sub(r"[\x00-\x1f\x7f]+", " ", value).strip()[:max_length]


@dataclass
class SanitizedTextResult:
    sanitized_text: str
    redacted_types: List[str]
    redaction_count: int


def redact_secrets(text: str) -> SanitizedTextResult:
    """Scrubs accidental credentials/tokens from raw email text before storage."""
    if not text:
        return SanitizedTextResult(sanitized_text="", redacted_types=[], redaction_count=0)

    sanitized = text
    redacted_types: List[str] = []
    redaction_count = 0

    for name, pattern in SECRET_PATTERNS:
        sanitized, count = pattern.subn(f"[{name} REDACTED]", sanitized)
        if count > 0:
            redaction_count += count
            redacted_types.append(name.lower())

    return SanitizedTextResult(
        sanitized_text=sanitized,
        redacted_types=redacted_types,
        redaction_count=redaction_count,
    )


# For names and texts: spaces around them do not count towards the minimum length
Trimmed = Annotated[str, StringConstraints(strip_whitespace=True)]
