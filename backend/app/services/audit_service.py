from __future__ import annotations
import datetime
import hashlib
import json
import uuid
from typing import Any, Optional

from sqlalchemy import desc, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, User

GENESIS_HASH = "0" * 64
HASH_VERSION = 2
# Arbitrary constant naming the Postgres advisory lock that serialises audit appends
_AUDIT_LOCK_KEY = 7_203_114_001


def compute_audit_hash(
    actor_name: str,
    action: str,
    entity_id: str,
    what_changed: str,
    prev_hash: str,
) -> str:
    """Version 1 formula, kept so rows written before the upgrade still verify."""
    seed = f"{actor_name}:{action}:{entity_id}:{what_changed}:{prev_hash}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def compute_entry_hash(entry: AuditLog, prev_hash: str) -> str:
    """Hash for a row using the formula it was written with."""
    if entry.hash_version == 1:
        return compute_audit_hash(entry.actor_name, entry.action, entry.entity_id, entry.what_changed, prev_hash)
    # Foreign keys are left out: ON DELETE SET NULL legitimately clears them later.
    payload = json.dumps(
        [
            entry.created_at.astimezone(datetime.timezone.utc).isoformat(),
            entry.actor_name,
            entry.actor_role,
            entry.action,
            entry.module_name,
            entry.entity_type,
            entry.entity_id,
            entry.ticket_serial_no,
            entry.what_changed,
            entry.details_json,
            prev_hash,
        ],
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


async def lock_audit(db: AsyncSession) -> None:
    """
    Held until commit, so two transactions can never chain onto the same predecessor. A transaction that
    also locks a ticket row takes this lock first; the other order could deadlock with an ordinary edit.
    """
    await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _AUDIT_LOCK_KEY})


async def record_audit(
    db: AsyncSession,
    *,
    actor: Optional[User],
    action: str,
    entity_type: str,
    entity_id: str,
    what_changed: str,
    project_id: Optional[uuid.UUID] = None,
    ticket_id: Optional[uuid.UUID] = None,
    ticket_serial_no: Optional[int] = None,
    module_name: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
    actor_name_override: Optional[str] = None,
    actor_role_override: Optional[str] = None,
) -> AuditLog:
    """Appends a SHA-256 hash-chained audit log row to PostgreSQL."""
    await lock_audit(db)
    prev_hash = (
        await db.execute(select(AuditLog.chain_hash).order_by(desc(AuditLog.seq)).limit(1))
    ).scalar_one_or_none() or GENESIS_HASH

    entry = AuditLog(
        project_id=project_id,
        ticket_id=ticket_id,
        ticket_serial_no=ticket_serial_no,
        actor_id=actor.id if actor else None,
        actor_name=(actor_name_override or (actor.name if actor else "System"))[:120],
        actor_role=(actor_role_override or (actor.role.name if actor and actor.role else "System"))[:80],
        action=action,
        module_name=module_name,
        entity_type=entity_type,
        entity_id=entity_id[:120],
        what_changed=what_changed,
        details_json=details or {},
        hash_version=HASH_VERSION,
        created_at=datetime.datetime.now(datetime.timezone.utc),
    )
    entry.chain_hash = compute_entry_hash(entry, prev_hash)
    db.add(entry)
    # Flush now so the next append in this same transaction sees this row
    await db.flush()
    return entry
