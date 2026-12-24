from __future__ import annotations
import hashlib
import hmac
import time
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.rate_limit import rate_limit
from app.db.session import get_db
from app.modules.email_ingestion.service import InboundEmail, IngestionRejected, ingest_email

router = APIRouter(prefix="/webhooks/email", tags=["Inbound Email Ingestion (Manual / Deterministic)"])


def generate_webhook_signature(timestamp: str, raw_body: bytes) -> str:
    """HMAC-SHA256 over "<timestamp>.<raw body>", so neither content nor time can be altered."""
    message = timestamp.encode("utf-8") + b"." + raw_body
    return hmac.new(settings.WEBHOOK_SECRET.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _verify_signature(raw_body: bytes, signature: Optional[str], timestamp: Optional[str]) -> None:
    if not signature:
        if settings.webhook_signature_required:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing webhook HMAC signature")
        return
    try:
        age = abs(time.time() - int(timestamp or ""))
    except ValueError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing or invalid webhook timestamp")
    if age > settings.WEBHOOK_TOLERANCE_SECONDS:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook timestamp outside tolerance")
    expected = generate_webhook_signature(timestamp or "", raw_body)
    if not hmac.compare_digest(signature.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook HMAC signature")


@router.post(
    "/inbound",
    dependencies=[Depends(rate_limit("webhook_inbound", lambda: settings.RATE_LIMIT_WEBHOOK_PER_MINUTE))],
)
async def receive_inbound_email(
    request: Request,
    payload: InboundEmail,
    x_webhook_signature: Optional[str] = Header(None),
    x_webhook_timestamp: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_db),
):
    """
    100% deterministic inbound email ingestion (Zero AI):
    1. HMAC-SHA256 verification (mandatory when REQUIRE_WEBHOOK_SIGNATURE=true / in production)
    2. Anti-loop suppression
    3. Message-ID deduplication persisted in EmailDeliveryLog
    4. Credential redaction (pure regex)
    5. Reply threading via subaddress token (+tk-...) or ticket number in subject
    6. Otherwise creates a manual-triage ticket in the mapped project with default Open status
    """
    _verify_signature(await request.body(), x_webhook_signature, x_webhook_timestamp)

    try:
        return await ingest_email(db, payload)
    except IngestionRejected as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
