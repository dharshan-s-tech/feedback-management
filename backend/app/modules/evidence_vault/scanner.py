import asyncio
import codecs
import logging
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple
from app.core.config import settings

logger = logging.getLogger("opsdesk.scanner")

class ScanVerdict(str, Enum):
    CLEAN = "clean"
    INFECTED = "infected"
    UNAVAILABLE = "unavailable"
    REJECTED_MIME = "rejected_mime"
    NOT_SCANNED = "not_scanned"  # accepted without a scan, because CLAMAV_POLICY is "optional"


DOWNLOADABLE = frozenset({ScanVerdict.CLEAN.value, ScanVerdict.NOT_SCANNED.value})


class ScannerDown(Exception):
    """clamd does not accept connections, so no other file can be scanned either."""

@dataclass
class ScanResult:
    verdict: ScanVerdict
    virus_name: Optional[str] = None
    reason: Optional[str] = None
    detected_mime: Optional[str] = None
    scanner_down: bool = False

PROGRAM_REFUSED = "Programs and scripts are not allowed"
TYPE_NAMES = {
    "image/png": "PNG",
    "image/jpeg": "JPG",
    "image/webp": "WebP",
    "application/pdf": "PDF",
    "video/mp4": "MP4",
    "video/webm": "WebM",
    "text/plain": "text files",
}


def _allowed_types_text() -> str:
    return "Allowed types: " + ", ".join(TYPE_NAMES.get(mime, mime) for mime in settings.ALLOWED_UPLOAD_MIME_TYPES)


def sniff_mime_type(data: bytes, declared_name: str = "") -> Tuple[bool, str, Optional[str]]:
    """
    Validates binary file magic bytes to prevent executable disguise attacks.
    Returns (is_allowed, detected_mime, reject_reason).
    """
    if not data:
        return False, "application/octet-stream", "The file is empty"

    # Check for executable and shell script signatures (Deny list)
    if data.startswith(b"MZ"):
        return False, "application/x-dosexec", PROGRAM_REFUSED
    if data.startswith(b"\x7fELF"):
        return False, "application/x-elf", PROGRAM_REFUSED
    if data.startswith(b"\xca\xfe\xba\xbe") or data.startswith(b"\xfe\xed\xfa\xce"):
        return False, "application/x-mach-binary", PROGRAM_REFUSED
    if data.startswith(b"#!"):
        return False, "text/x-shellscript", PROGRAM_REFUSED

    detected = _detect_mime(data)
    if detected is None:
        return False, "application/octet-stream", _allowed_types_text()
    if detected not in settings.ALLOWED_UPLOAD_MIME_TYPES:
        return False, detected, _allowed_types_text()
    return True, detected, None


def _detect_mime(data: bytes) -> Optional[str]:
    """The content decides the type; the file name and declared type are never trusted."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "video/mp4"
    if data.startswith(b"\x1aE\xdf\xa3"):
        return "video/webm"
    # Plain text (logs, HAR, JSON, snippets): the whole file must be UTF-8 without NUL bytes
    if b"\x00" in data:
        return None
    try:
        decoder = codecs.getincrementaldecoder("utf-8")()
        for start in range(0, len(data), 1 << 20):
            decoder.decode(data[start:start + (1 << 20)])
        decoder.decode(b"", final=True)
        return "text/plain"
    except UnicodeDecodeError:
        return None

class ClamAVScanner:
    """
    Asynchronous TCP streaming client for ClamAV daemon (clamd) using INSTREAM protocol.
    Adheres to the fail-closed PolicyRequired design pattern and magic-byte sniffing.
    """
    def __init__(self, host: str = settings.CLAMAV_HOST, port: int = settings.CLAMAV_PORT):
        self.host = host
        self.port = port

    async def scan_bytes(self, data: bytes, declared_name: str = "") -> ScanResult:
        """
        Sniffs magic bytes then streams binary payload to clamd over TCP socket.
        """
        # 1. Magic-byte MIME sniffing
        is_allowed, detected_mime, reject_reason = await asyncio.to_thread(sniff_mime_type, data, declared_name)
        if not is_allowed:
            return ScanResult(
                verdict=ScanVerdict.REJECTED_MIME,
                reason=reject_reason,
                detected_mime=detected_mime
            )

        # 2. Stream to ClamAV daemon
        try:
            resp_str = await asyncio.wait_for(self._instream(data), timeout=settings.CLAMAV_TIMEOUT_SECONDS)
        except Exception as exc:
            if settings.CLAMAV_POLICY == "required":
                logger.error("ClamAV unreachable, quarantining upload: %r", exc)
                return ScanResult(
                    verdict=ScanVerdict.UNAVAILABLE,
                    reason="Antivirus scanner unreachable. File quarantined until it can be scanned.",
                    detected_mime=detected_mime,
                    scanner_down=isinstance(exc, ScannerDown),
                )
            logger.warning("ClamAV unreachable, accepting upload unscanned (CLAMAV_POLICY=optional): %r", exc)
            return ScanResult(
                verdict=ScanVerdict.NOT_SCANNED,
                reason="Scanner optional",
                detected_mime=detected_mime,
                scanner_down=isinstance(exc, ScannerDown),
            )

        # Replies are "stream: OK", "stream: <signature> FOUND" or "<message> ERROR". Compare the
        # ending, because a signature name may itself contain "OK".
        if resp_str.endswith("FOUND"):
            virus = resp_str.removesuffix("FOUND").removeprefix("stream:").strip()
            return ScanResult(
                verdict=ScanVerdict.INFECTED,
                virus_name=virus,
                reason=f"The virus scanner found a virus ({virus})",
                detected_mime=detected_mime,
            )
        if resp_str == "stream: OK":
            return ScanResult(verdict=ScanVerdict.CLEAN, detected_mime=detected_mime)
        logger.error("Unexpected ClamAV response: %s", resp_str)
        return ScanResult(
            verdict=ScanVerdict.UNAVAILABLE,
            reason=f"Unexpected scanner response: {resp_str}",
            detected_mime=detected_mime,
        )

    async def _instream(self, data: bytes) -> str:
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), timeout=3.0)
        except (OSError, asyncio.TimeoutError) as exc:
            raise ScannerDown(repr(exc)) from exc
        try:
            writer.write(b"zINSTREAM\0")
            view = memoryview(data)
            for start in range(0, len(view), 1 << 16):
                chunk = view[start:start + (1 << 16)]
                writer.write(len(chunk).to_bytes(4, byteorder="big") + bytes(chunk))
                await writer.drain()
            writer.write((0).to_bytes(4, byteorder="big"))
            await writer.drain()
            response = await reader.read(4096)
            return response.decode("utf-8", errors="ignore").strip("\0\r\n ")
        finally:
            writer.close()
