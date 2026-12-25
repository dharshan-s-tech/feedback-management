"""Keeps accepted files in the vault. Used by uploads and by files that arrive by email."""
from __future__ import annotations
import asyncio
import os
import uuid
from typing import Optional

from fastapi import HTTPException

from app.core.config import settings
from app.core.sanitizer import single_line
from app.models import Attachment
from app.modules.evidence_vault.scanner import ScanResult


def vault_path(storage_key: str) -> str:
    """Resolves a storage key and guarantees that the result stays inside the vault."""
    root = os.path.realpath(settings.VAULT_STORAGE_DIR)
    path = os.path.realpath(os.path.join(root, storage_key))
    if os.path.commonpath([root, path]) != root:
        raise HTTPException(status_code=404, detail="This file is no longer available")
    return path


def _write_file(path: str, content: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "xb") as f:
        f.write(content)


async def store_attachment(
    *,
    ticket_id: uuid.UUID,
    uploaded_by_id: Optional[uuid.UUID],
    file_name: str,
    content: bytes,
    scan: ScanResult,
    is_resolution_proof: bool = False,
) -> Attachment:
    """Writes the file and returns its row. When the row cannot be saved, call discard_attachment."""
    att_id = uuid.uuid4()
    raw_name = os.path.basename(file_name.replace("\\", "/"))
    storage_key = att_id.hex  # the name chosen by the sender never reaches the filesystem
    await asyncio.to_thread(_write_file, vault_path(storage_key), content)
    return Attachment(
        id=att_id,
        ticket_id=ticket_id,
        uploaded_by_id=uploaded_by_id,
        file_name=single_line(raw_name, 200) or "attachment.bin",
        mime_type=scan.detected_mime or "application/octet-stream",
        size_bytes=len(content),
        storage_key=storage_key,
        scan_verdict=scan.verdict.value,
        is_resolution_proof=is_resolution_proof,
    )


async def discard_attachment(att: Attachment) -> None:
    await asyncio.to_thread(os.unlink, vault_path(att.storage_key or ""))
