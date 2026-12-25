from __future__ import annotations
import asyncio
import hashlib
import hmac
import os
import time
import uuid
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, HttpUrl, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import assert_any_permission, get_current_user, load_ticket_for_user, user_rate_limit
from app.core.options import SCAN_VERDICTS
from app.core.sanitizer import single_line
from app.db.session import get_db
from app.models import Attachment, Ticket, User
from app.modules.evidence_vault.scanner import DOWNLOADABLE, ClamAVScanner, ScanVerdict
from app.modules.evidence_vault.storage import discard_attachment, store_attachment, vault_path
from app.services.audit_service import record_audit

router = APIRouter(prefix="/evidence", tags=["Evidence Vault & ClamAV"])

ATTACH_PERMISSIONS = (
    "ticket:create_client",
    "ticket:create_internal",
    "ticket:comment_client",
    "ticket:comment_internal",
    "ticket:update_dev_status",
)
LINK_VERDICT = "link"  # nothing is stored here, so there is nothing to scan or to download
MAX_LINK_LENGTH = 2000


class LinkCreate(BaseModel):
    ticket_id: uuid.UUID
    url: str = Field(..., max_length=MAX_LINK_LENGTH)


def clean_link(text: str) -> str:
    """A complete http(s) address. Others, e.g. javascript:, would run in the browser of whoever opens them."""
    text = text.strip()
    try:
        url = TypeAdapter(HttpUrl).validate_python(text if "://" in text else f"https://{text}")
    except ValidationError:
        url = None
    # "https://bank.example@evil.example" looks like the bank, but opens the other site
    if url is None or url.username or url.password or "." not in (url.host or "") or len(str(url)) > MAX_LINK_LENGTH:
        raise HTTPException(status_code=422, detail="Please enter a full web address that starts with https://")
    return str(url)


def _sign_download(attachment_id: str, expires_at: int) -> str:
    msg = f"{attachment_id}:{expires_at}".encode("utf-8")
    return hmac.new(settings.SECRET_KEY.encode("utf-8"), msg, hashlib.sha256).hexdigest()


@router.post(
    "/upload",
    dependencies=[Depends(user_rate_limit("evidence_upload", lambda: settings.RATE_LIMIT_UPLOAD_PER_MINUTE))],
)
async def upload_ticket_evidence(
    ticket_id: uuid.UUID = Form(...),
    is_resolution_proof: bool = Form(False),
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ticket, proj, _, perms = await load_ticket_for_user(db, user, ticket_id)
    assert_any_permission(user, perms, *ATTACH_PERMISSIONS)

    limit = settings.MAX_UPLOAD_SIZE_BYTES
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(status_code=413, detail=f"File exceeds the {limit / 1024 / 1024:g} MB limit")

    await db.commit()  # gives the connection back: a scan can take a while
    scanner = ClamAVScanner()
    scan_res = await scanner.scan_bytes(content, file.filename or "")

    if scan_res.verdict in (ScanVerdict.INFECTED, ScanVerdict.REJECTED_MIME):
        raise HTTPException(
            status_code=422,
            detail=f"This file was not accepted: {scan_res.reason or scan_res.virus_name}",
        )

    att = await store_attachment(
        ticket_id=ticket.id,
        uploaded_by_id=user.id,
        file_name=file.filename or "",
        content=content,
        scan=scan_res,
        is_resolution_proof=is_resolution_proof,
    )
    db.add(att)
    await record_audit(
        db,
        actor=user,
        action="evidence.uploaded",
        entity_type="attachment",
        entity_id=str(att.id),
        project_id=proj.id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        what_changed=f"Uploaded evidence '{att.file_name}' ({SCAN_VERDICTS.get(att.scan_verdict, att.scan_verdict)})",
    )
    try:
        await db.commit()
    except Exception:
        await discard_attachment(att)
        raise
    return {
        "status": "success",
        "attachment": {
            "id": str(att.id),
            "file_name": att.file_name,
            "mime_type": att.mime_type,
            "size_bytes": att.size_bytes,
            "scan_verdict": att.scan_verdict,
        },
    }


@router.post(
    "/link",
    dependencies=[Depends(user_rate_limit("evidence_upload", lambda: settings.RATE_LIMIT_UPLOAD_PER_MINUTE))],
)
async def add_ticket_link(
    payload: LinkCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Attaches a link to a file that is stored elsewhere. The server never opens it."""
    ticket, proj, _, perms = await load_ticket_for_user(db, user, payload.ticket_id)
    assert_any_permission(user, perms, *ATTACH_PERMISSIONS)
    url = clean_link(payload.url)
    parts = urlsplit(url)
    att = Attachment(
        id=uuid.uuid4(),
        ticket_id=ticket.id,
        uploaded_by_id=user.id,
        file_name=single_line(f"{parts.netloc}{parts.path}".rstrip("/"), 200),  # shows where it leads
        mime_type="text/uri-list",
        size_bytes=0,
        link_url=url,
        scan_verdict=LINK_VERDICT,
    )
    db.add(att)
    await record_audit(
        db,
        actor=user,
        action="evidence.uploaded",
        entity_type="attachment",
        entity_id=str(att.id),
        project_id=proj.id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        what_changed=f"Added the link '{att.file_name}'",
    )
    await db.commit()
    return {"status": "success", "attachment": {"id": str(att.id), "file_name": att.file_name, "link_url": att.link_url}}


@router.get("/{attachment_id}/download-url")
async def get_presigned_download_url(
    attachment_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    att = (await db.execute(select(Attachment).where(Attachment.id == attachment_id))).scalar_one_or_none()
    if not att:
        raise HTTPException(status_code=404, detail="Attachment not found")
    await load_ticket_for_user(db, user, att.ticket_id)

    if att.scan_verdict not in DOWNLOADABLE:
        raise HTTPException(status_code=403, detail=f"This file cannot be downloaded: {SCAN_VERDICTS.get(att.scan_verdict, att.scan_verdict)}")

    ttl = settings.PRESIGNED_URL_TTL_SECONDS
    expires = int(time.time()) + ttl
    sig = _sign_download(str(att.id), expires)
    return {
        "attachment_id": str(att.id),
        "download_url": f"{settings.API_V1_STR}/evidence/{att.id}/file?expires={expires}&sig={sig}",
        "expires_in_seconds": ttl,
    }


@router.get("/{attachment_id}/file")
async def download_presigned_file(
    attachment_id: uuid.UUID,
    expires: int = Query(...),
    sig: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    if time.time() > expires:
        raise HTTPException(status_code=403, detail="Presigned URL expired")
    expected = _sign_download(str(attachment_id), expires)
    if not hmac.compare_digest(sig.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=403, detail="Invalid presigned signature")

    att = (
        await db.execute(
            select(Attachment)
            .join(Ticket, Ticket.id == Attachment.ticket_id)
            .where(Attachment.id == attachment_id, Ticket.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if not att or att.scan_verdict not in DOWNLOADABLE:
        raise HTTPException(status_code=404, detail="Attachment unavailable")

    path = vault_path(att.storage_key)
    if not await asyncio.to_thread(os.path.exists, path):
        raise HTTPException(status_code=404, detail="This file is no longer available")
    return FileResponse(path, media_type=att.mime_type, filename=att.file_name, headers={"Cache-Control": "private, no-store"})
