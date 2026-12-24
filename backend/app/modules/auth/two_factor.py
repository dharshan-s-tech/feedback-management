"""Managing two-factor sign-in for the signed-in user. The sign-in step itself is /auth/login/2fa."""
from __future__ import annotations
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import get_session_user
from app.core.rate_limit import clear_limit, enforce_limit
from app.core.security import verify_password_async
from app.db.session import get_db
from app.models import User
from app.modules.auth.router import SecondFactorCode, start_session
from app.services import two_factor
from app.services.audit_service import record_audit
from app.services.email_service import email_dispatcher

router = APIRouter(prefix="/auth/2fa", tags=["Two-Factor Authentication"])


class PasswordConfirmation(BaseModel):
    password: str = Field(..., max_length=128)


class CodeConfirmation(BaseModel):
    code: SecondFactorCode


class FullConfirmation(PasswordConfirmation, CodeConfirmation):
    pass


async def _confirm(db: AsyncSession, user: User, *, password: str | None = None, code: str | None = None) -> None:
    """Locks the user row, then checks password and code. Wrong attempts are counted per account."""
    scope = "2fa_manage"
    await enforce_limit(
        scope, str(user.id), settings.RATE_LIMIT_LOGIN_PER_ACCOUNT, settings.LOGIN_LOCKOUT_WINDOW_SECONDS
    )
    if password is not None and not await verify_password_async(password, user.password_hash):
        raise HTTPException(status_code=400, detail="Password is incorrect")
    await db.refresh(user, with_for_update=True)
    if code is not None and not two_factor.use_code(user, code):
        raise HTTPException(status_code=400, detail="That code is not valid. Check the time on your phone and try again.")
    await clear_limit(scope, str(user.id))


async def record_two_factor_change(db: AsyncSession, *, actor: User, user: User, action: str, summary: str) -> None:
    """Audit entry plus an email to the account owner, who should hear about changes they did not make."""
    await record_audit(
        db, actor=actor, action=action, entity_type="user", entity_id=str(user.id), what_changed=f"{summary} for '{user.name}'"
    )
    await email_dispatcher.dispatch_and_log(
        db,
        project_id=None,
        ticket_id=None,
        event_type="two_factor_changed",
        to_emails=[user.email],
        cc_emails=[],
        subject="Two-factor sign-in was changed on your account",
        body_text=(
            f"Hello {user.name},\n\n{summary} for your account.\n\n"
            "If you did not expect this, change your password and contact an administrator immediately."
        ),
        skip_dedup=True,
    )


@router.post("/setup")
async def begin_setup(
    payload: PasswordConfirmation, user: User = Depends(get_session_user), db: AsyncSession = Depends(get_db)
) -> Dict[str, str]:
    """Step 1: returns a new secret. Nothing changes at sign-in until /enable confirms it."""
    if not settings.TWO_FACTOR_ENABLED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Two-factor sign-in is not available here")
    await _confirm(db, user, password=payload.password)
    if user.totp_enabled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-factor sign-in is already on")
    enrolment = two_factor.begin_enrolment(user)
    await db.commit()
    return enrolment


@router.post("/enable")
async def enable(
    payload: CodeConfirmation,
    response: Response,
    user: User = Depends(get_session_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Step 2: a valid code proves the app is set up. Other devices are signed out."""
    if user.totp_enabled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-factor sign-in is already on")
    if not user.totp_secret_enc:
        raise HTTPException(status_code=400, detail="Start the setup first")
    await _confirm(db, user, code=payload.code)
    if user.totp_enabled:  # a parallel request was faster
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-factor sign-in is already on")
    user.totp_enabled = True
    user.token_version += 1
    codes = two_factor.issue_recovery_codes(user)
    await record_two_factor_change(
        db, actor=user, user=user, action="user.two_factor_enabled", summary="Two-factor sign-in was turned on"
    )
    await db.commit()
    start_session(response, user)
    return {"status": "success", "recovery_codes": codes}


@router.post("/disable")
async def disable(
    payload: FullConfirmation,
    response: Response,
    user: User = Depends(get_session_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, str]:
    if not user.totp_enabled:
        raise HTTPException(status_code=400, detail="Two-factor sign-in is not on")
    if two_factor.is_required(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Your organization requires two-factor sign-in")
    await _confirm(db, user, password=payload.password, code=payload.code)
    two_factor.clear(user)
    user.token_version += 1
    await record_two_factor_change(
        db, actor=user, user=user, action="user.two_factor_disabled", summary="Two-factor sign-in was turned off"
    )
    await db.commit()
    start_session(response, user)
    return {"status": "success"}


@router.post("/recovery-codes")
async def renew_recovery_codes(
    payload: FullConfirmation, user: User = Depends(get_session_user), db: AsyncSession = Depends(get_db)
) -> Dict[str, Any]:
    if not user.totp_enabled:
        raise HTTPException(status_code=400, detail="Two-factor sign-in is not on")
    await _confirm(db, user, password=payload.password, code=payload.code)
    codes = two_factor.issue_recovery_codes(user)
    await record_two_factor_change(
        db, actor=user, user=user, action="user.recovery_codes_renewed", summary="New recovery codes were created"
    )
    await db.commit()
    return {"status": "success", "recovery_codes": codes}
