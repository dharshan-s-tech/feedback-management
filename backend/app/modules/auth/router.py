from __future__ import annotations
import datetime
import hmac
import re
import uuid
from typing import Annotated, Any, Dict, List, Optional

import jwt
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import get_current_user, get_effective_role_and_permissions, get_session_user, validate_assignee
from app.core.options import AVAILABILITIES, SIGNUP_TYPES, as_list, field_names, one_of
from app.core.rate_limit import clear_limit, enforce_limit, rate_limit
from app.core.security import (
    PASSWORD_MIN_DISTINCT,
    NewPassword,
    consume_refresh_jti,
    create_token,
    decode_token,
    hash_password_async,
    is_token_revoked,
    revoke_token_jti,
    verify_password_async,
)
from app.core.sanitizer import Trimmed
from app.db.session import get_db
from app.models import Role, Team, TeamMembership, User
from app.services import two_factor
from app.services.audit_service import record_audit
from app.services.email_service import email_dispatcher

router = APIRouter(prefix="/auth", tags=["Authentication"])


# Arbitrary constant naming the lock that makes first-admin creation a one-time operation
_SETUP_LOCK_KEY = 7_203_114_002


def _auth_limit(scope: str):
    return Depends(rate_limit(scope, lambda: settings.RATE_LIMIT_AUTH_PER_MINUTE))


USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")


def _clean_username(raw: str) -> str:
    val = raw.strip().lower()
    if not USERNAME_RE.match(val):
        raise HTTPException(
            status_code=400,
            detail="Username must be 3–64 characters using lowercase letters, numbers, dots, underscores, or hyphens",
        )
    return val


async def _generate_unique_username(db: AsyncSession, email: str, preferred: Optional[str] = None) -> str:
    if preferred and preferred.strip():
        candidate = _clean_username(preferred)
        dup = (await db.execute(select(User.id).where(func.lower(User.username) == candidate))).scalar_one_or_none()
        if dup:
            raise HTTPException(status_code=400, detail=f"Username '{candidate}' is already taken")
        return candidate

    base = re.sub(r"[^a-z0-9._-]", "", email.split("@")[0].lower()).lstrip("._-")
    if len(base) < 3:
        base = f"user_{base}" if base else "user"
    candidate = base[:56]
    idx = 2
    while (await db.execute(select(User.id).where(func.lower(User.username) == candidate))).scalar_one_or_none():
        candidate = f"{base[:50]}_{idx}"
        idx += 1
    return candidate


class LoginRequest(BaseModel):
    identifier: Optional[str] = Field(None, max_length=254)
    email: Optional[str] = Field(None, max_length=254)
    password: str = Field(..., max_length=128)


SecondFactorCode = Annotated[str, Field(min_length=6, max_length=40)]


class TwoFactorLoginRequest(BaseModel):
    challenge_token: str = Field(..., max_length=2048)
    code: SecondFactorCode


class InitialSetupRequest(BaseModel):
    name: Trimmed = Field(..., min_length=2, max_length=120)
    username: Optional[Trimmed] = Field(None, min_length=3, max_length=64)
    email: EmailStr
    password: NewPassword
    setup_token: Optional[str] = Field(None, max_length=256)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., max_length=2048)
    new_password: NewPassword


class RegisterRequest(BaseModel):
    name: Trimmed = Field(..., min_length=2, max_length=120)
    username: Optional[Trimmed] = Field(None, min_length=3, max_length=64)
    email: EmailStr
    password: NewPassword
    account_type: str = Field("client", pattern=one_of(SIGNUP_TYPES))


class VerifyEmailRequest(BaseModel):
    token: str = Field(..., max_length=4096)


MAX_COLUMN_FILTERS = 20


class PreferencesUpdate(BaseModel):
    theme: Optional[str] = None
    column_filters: Optional[
        Annotated[
            Dict[Annotated[str, Field(max_length=40)], Annotated[List[Annotated[str, Field(max_length=64)]], Field(max_length=50)]],
            Field(max_length=MAX_COLUMN_FILTERS),
        ]
    ] = None
    availability: Optional[str] = None


class ProfileUpdate(BaseModel):
    name: Optional[Trimmed] = Field(None, min_length=2, max_length=120)
    username: Optional[Trimmed] = Field(None, min_length=3, max_length=64)
    email: Optional[EmailStr] = None
    current_password: Optional[str] = Field(None, max_length=128)  # required to change the email
    initials: Optional[Trimmed] = Field(None, min_length=1, max_length=4)
    shift: Optional[Trimmed] = Field(None, min_length=1, max_length=80)
    availability: Optional[str] = Field(None, pattern=one_of(AVAILABILITIES))
    backup_assignee_id: Optional[str] = None
    job_title: Optional[str] = Field(None, max_length=120)
    phone: Optional[str] = Field(None, max_length=40)
    timezone: Optional[str] = Field(None, max_length=64)
    status_note: Optional[str] = Field(None, max_length=160)
    theme: Optional[str] = Field(None, pattern="^(light|dark)$")
    notify_on_assign: Optional[bool] = None
    notify_on_status_change: Optional[bool] = None


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: NewPassword


def _serialize_user_profile(
    user: User,
    perms: set[str],
    teams: List[Dict[str, Any]],
    related_names: Optional[Dict[uuid.UUID, str]] = None,
) -> Dict[str, Any]:
    names = related_names or {}
    return {
        "id": str(user.id),
        "name": user.name,
        "username": user.username,
        "email": user.email,
        "initials": user.initials,
        "seniority": user.seniority,
        "availability": user.availability,
        "shift": user.shift,
        "reports_to_id": str(user.reports_to_id) if user.reports_to_id else None,
        "reports_to_name": names.get(user.reports_to_id) if user.reports_to_id else None,
        "backup_assignee_id": str(user.backup_assignee_id) if user.backup_assignee_id else None,
        "backup_assignee_name": names.get(user.backup_assignee_id) if user.backup_assignee_id else None,
        "preferences": user.preferences or {},
        "project_flags": [] if user.role.dashboard_archetype == "client" else user.project_flags,
        "role": {
            "id": str(user.role.id),
            "slug": user.role.slug,
            "name": user.role.name,
            "dashboard_archetype": user.role.dashboard_archetype,
            "ticket_form_mode": user.role.ticket_form_mode,
            "hierarchy_rank": user.role.hierarchy_rank,
        },
        "permissions": sorted(list(perms)),
        "has_all_permissions": user.role.slug == "super_admin",
        "teams": teams,
        "two_factor": two_factor.status_of(user),
    }


async def _load_related_user_names(db: AsyncSession, user: User) -> Dict[uuid.UUID, str]:
    ids = [uid for uid in (user.reports_to_id, user.backup_assignee_id) if uid is not None]
    if not ids:
        return {}
    res = await db.execute(select(User.id, User.name).where(User.id.in_(ids)))
    return {uid: name for uid, name in res.all()}


async def _load_user_teams(db: AsyncSession, user_id) -> List[Dict[str, Any]]:
    res = await db.execute(
        select(Team, TeamMembership.team_role)
        .join(TeamMembership, TeamMembership.team_id == Team.id)
        .where(TeamMembership.user_id == user_id, Team.is_active.is_(True))
    )
    return [
        {"id": str(t.id), "name": t.name, "team_type": t.team_type, "team_role": trole}
        for t, trole in res.all()
    ]


def _set_auth_cookies(response: Response, access_tok: str, refresh_tok: str) -> None:
    response.set_cookie(
        key="access_token",
        value=access_tok,
        httponly=True,
        samesite="lax",
        secure=settings.effective_cookie_secure,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
    response.set_cookie(
        key="refresh_token",
        value=refresh_tok,
        httponly=True,
        samesite="lax",
        secure=settings.effective_cookie_secure,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )


def _initials(name: str, fallback: str = "US") -> str:
    return "".join(part[0] for part in name.split()).upper()[:2] or fallback


def start_session(response: Response, user: User) -> str:
    """Issues access + refresh cookies bound to the user's current token version."""
    access_tok, _ = create_token(
        subject=str(user.id),
        token_type="access",
        expires_delta=datetime.timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        extra_claims={"role": user.role.slug, "ver": user.token_version},
    )
    refresh_tok, _ = create_token(
        subject=str(user.id),
        token_type="refresh",
        expires_delta=datetime.timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        extra_claims={"ver": user.token_version},
    )
    _set_auth_cookies(response, access_tok, refresh_tok)
    return access_tok


async def create_first_super_admin(
    db: AsyncSession, *, name: str, email: str, password: str, username: Optional[str] = None
) -> Optional[User]:
    """Creates the first Super Admin, or returns None when any user already exists."""
    await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _SETUP_LOCK_KEY})
    if (await db.execute(select(func.count(User.id)))).scalar_one() > 0:
        return None

    sa_role = (await db.execute(select(Role).where(Role.slug == "super_admin"))).scalar_one_or_none()
    if not sa_role:
        raise HTTPException(status_code=500, detail="System roles not initialized")

    clean_name = name.strip()
    clean_email = email.lower().strip()
    user = User(
        name=clean_name,
        username=await _generate_unique_username(db, clean_email, username),
        email=clean_email,
        initials=_initials(clean_name, "SA"),
        password_hash=await hash_password_async(password),
        role_id=sa_role.id,
        seniority="lead",
        shift="Standard",
        last_active_at=datetime.datetime.now(datetime.timezone.utc),
        preferences={"theme": "light"},
    )
    db.add(user)
    await db.flush()
    await record_audit(
        db,
        actor=user,
        actor_name_override=user.name,
        actor_role_override=sa_role.name,
        action="system.super_admin_initialized",
        entity_type="user",
        entity_id=str(user.id),
        what_changed=f"Initialized workspace with Super Admin '{user.name}' ({user.email})",
    )
    await db.commit()
    await db.refresh(user)
    return user


@router.get("/setup-status")
async def get_setup_status(db: AsyncSession = Depends(get_db)):
    """Workspace initialization state and the public policies the sign-in page needs."""
    count = (await db.execute(select(func.count(User.id)))).scalar_one()
    return {
        "needs_setup": count == 0,
        "setup_token_required": settings.setup_token_required,
        "allow_client_signup": settings.ALLOW_PUBLIC_CLIENT_SIGNUP,
        "allow_staff_signup": settings.ALLOW_PUBLIC_STAFF_SIGNUP,
        "signup_types": as_list({
            key: label
            for key, label in SIGNUP_TYPES.items()
            if (settings.ALLOW_PUBLIC_CLIENT_SIGNUP if key == "client" else settings.ALLOW_PUBLIC_STAFF_SIGNUP)
        }),
        "password_min_length": settings.PASSWORD_MIN_LENGTH,
        "password_min_distinct": PASSWORD_MIN_DISTINCT,
        "two_factor_available": settings.TWO_FACTOR_ENABLED,
    }


@router.post("/setup-admin", status_code=status.HTTP_201_CREATED, dependencies=[_auth_limit("auth_setup")])
async def setup_initial_super_admin(
    payload: InitialSetupRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """One-time bootstrap creating the very first Super Admin on a clean database."""
    if settings.setup_token_required:
        if not settings.SETUP_TOKEN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Browser setup is disabled. Configure SETUP_TOKEN or BOOTSTRAP_ADMIN_EMAIL on the server.",
            )
        supplied = (payload.setup_token or "").encode("utf-8")
        if not hmac.compare_digest(supplied, settings.SETUP_TOKEN.encode("utf-8")):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid setup token")

    user = await create_first_super_admin(
        db, name=payload.name, email=str(payload.email), password=payload.password, username=payload.username
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workspace already initialized. Please sign in.",
        )
    access_tok = start_session(response, user)
    _, perms = await get_effective_role_and_permissions(db, user)
    return {
        "status": "success",
        "access_token": access_tok,
        "user": _serialize_user_profile(user, perms, []),
    }


async def _send_verification(db: AsyncSession, user: User, address: str) -> None:
    """Emails a link proving control of `address`: a new account's own one, or one the user wants to change to."""
    token, _ = create_token(
        subject=str(user.id),
        token_type="email_verify",
        expires_delta=datetime.timedelta(hours=settings.EMAIL_VERIFICATION_EXPIRE_HOURS),
        extra_claims={"ver": user.token_version, "email": address},
    )
    await email_dispatcher.dispatch_and_log(
        db,
        project_id=None,
        ticket_id=None,
        event_type="email_verification",
        to_emails=[address],
        cc_emails=[],
        subject="Confirm your Opsdesk email address",
        body_text=(
            f"Hello {user.name},\n\nConfirm this address within {settings.EMAIL_VERIFICATION_EXPIRE_HOURS} hours:\n\n"
            f"{settings.FRONTEND_BASE_URL}/verify-email#token={token}\n\n"
            "If you did not request this, ignore this email and do not open the link."
        ),
        skip_dedup=True,
    )


@router.post("/verify-email", dependencies=[_auth_limit("auth_verify")])
async def verify_email(payload: VerifyEmailRequest, db: AsyncSession = Depends(get_db)):
    invalid = HTTPException(status_code=400, detail="This confirmation link is invalid or has expired")
    try:
        claims = decode_token(payload.token)
        user_id = uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError):
        raise invalid
    user = (await db.execute(select(User).where(User.id == user_id).with_for_update())).scalar_one_or_none()
    if claims.get("type") != "email_verify" or not user or claims.get("ver") != user.token_version:
        raise invalid

    address = claims["email"]
    if address != user.email:
        taken = (await db.execute(select(User.id).where(User.email == address))).scalar_one_or_none()
        if taken:
            raise HTTPException(status_code=400, detail="This email is already registered")
        await _notify_old_address(db, user, address)
        user.email = address
        user.token_version += 1  # signs out every device and voids older links
    if not user.email_verified or claims["ver"] != user.token_version:
        await record_audit(
            db,
            actor=user,
            action="user.email_verified",
            entity_type="user",
            entity_id=str(user.id),
            what_changed=f"User '{user.name}' confirmed their email address",
        )
    user.email_verified = True
    await db.commit()
    return {"status": "success", "pending_approval": not user.is_active}


async def _notify_old_address(db: AsyncSession, user: User, new_email: str) -> None:
    await email_dispatcher.dispatch_and_log(
        db,
        project_id=None,
        ticket_id=None,
        event_type="email_changed",
        to_emails=[user.email],
        cc_emails=[],
        subject="Your Opsdesk sign-in email was changed",
        body_text=(
            f"The sign-in email of your account was changed to {new_email}. "
            "If this was not you, contact an administrator immediately."
        ),
        skip_dedup=True,
    )


@router.post("/register", status_code=status.HTTP_201_CREATED, dependencies=[_auth_limit("auth_register")])
async def register_user(
    payload: RegisterRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """
    Self-registration for Clients (active immediately unless AUTO_APPROVE_CLIENT_SIGNUP=false, with
    zero project access until assigned) and Developers / Business Support (pending approval).
    """
    is_client = payload.account_type == "client"
    if is_client and not settings.ALLOW_PUBLIC_CLIENT_SIGNUP:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public client self-registration is disabled. Please contact an administrator.",
        )
    if not is_client and not settings.ALLOW_PUBLIC_STAFF_SIGNUP:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public staff self-registration is disabled. Please contact an administrator.",
        )
    if (await db.execute(select(func.count(User.id)))).scalar_one() == 0:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Workspace is not initialized yet")

    clean_email = str(payload.email).lower().strip()
    dup = (await db.execute(select(User.id).where(User.email == clean_email))).scalar_one_or_none()
    if dup:
        raise HTTPException(status_code=400, detail="An account with this email already exists")

    role_slug_map = {
        "client": ("client", "na", settings.AUTO_APPROVE_CLIENT_SIGNUP),
        "developer": ("junior_dev", "junior", False),
        "business_support": ("business_support", "lead", False),
    }
    target_slug, seniority, auto_active = role_slug_map[payload.account_type]
    role = (await db.execute(select(Role).where(Role.slug == target_slug))).scalar_one_or_none()
    if not role:
        raise HTTPException(status_code=500, detail="Target role not configured")

    clean_name = payload.name.strip()
    user = User(
        name=clean_name,
        username=await _generate_unique_username(db, clean_email, payload.username),
        email=clean_email,
        initials=_initials(clean_name),
        password_hash=await hash_password_async(payload.password),
        role_id=role.id,
        seniority=seniority,
        is_active=auto_active,
        pending_approval=not auto_active,
        email_verified=not settings.email_verification_required,
        preferences={"theme": "light"},
    )
    db.add(user)
    await db.flush()
    if not user.email_verified:
        await _send_verification(db, user, user.email)

    await record_audit(
        db,
        actor=user,
        actor_name_override=user.name,
        actor_role_override=role.name,
        action="user.registered",
        entity_type="user",
        entity_id=str(user.id),
        what_changed=f"Self-registered as {role.name} ({'active' if auto_active else 'pending approval'})",
    )
    await db.commit()
    await db.refresh(user)

    if not user.email_verified:
        approval = "" if auto_active else " An administrator must also approve your account."
        return {
            "status": "pending_verification",
            "pending_approval": not auto_active,
            "message": f"We sent a confirmation link to {user.email}. Open it to activate your account.{approval}",
        }
    if not auto_active:
        return {
            "status": "pending_approval",
            "pending_approval": True,
            "message": f"Registration received for {user.email}. A Super Admin / Admin must approve your {role.name} account before sign-in.",
        }

    access_tok = start_session(response, user)
    _, perms = await get_effective_role_and_permissions(db, user)
    return {
        "status": "success",
        "pending_approval": False,
        "access_token": access_tok,
        "user": _serialize_user_profile(user, perms, []),
    }


@router.post("/login", dependencies=[_auth_limit("auth_login")])
async def login(payload: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    raw_id = (payload.identifier or payload.email or "").strip().lower()
    if not raw_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username or email is required")
    user = (
        await db.execute(select(User).where(or_(User.email == raw_id, func.lower(User.username) == raw_id)))
    ).scalar_one_or_none()
    # Counted per account as well, so distributed guessing cannot sidestep the per-IP limit.
    # Keyed on the user so email and username share one budget.
    await enforce_limit(
        "login_account",
        str(user.id) if user else raw_id,
        settings.RATE_LIMIT_LOGIN_PER_ACCOUNT,
        settings.LOGIN_LOCKOUT_WINDOW_SECONDS,
    )
    if not await verify_password_async(payload.password, user.password_hash if user else None) or not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username, email, or password")
    if not user.email_verified:
        # The password was right, so this is the account's creator: replace a lost or expired link
        try:
            await enforce_limit("verify_mail", str(user.id), settings.RATE_LIMIT_PASSWORD_RESET_PER_HOUR, 3600)
        except HTTPException:
            pass  # enough links were sent this hour
        else:
            await _send_verification(db, user, user.email)
            await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Confirm your email address first. Check your inbox for the confirmation link.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is waiting for approval by an administrator"
            if user.pending_approval
            else "Your account is deactivated. Please contact your administrator",
        )
    if user.totp_enabled:
        # Right password, but no session yet: the token only opens /login/2fa
        challenge, _ = create_token(
            subject=str(user.id),
            token_type="2fa_challenge",
            expires_delta=datetime.timedelta(minutes=settings.TWO_FACTOR_CHALLENGE_MINUTES),
            extra_claims={"ver": user.token_version},
        )
        return {"status": "two_factor_required", "challenge_token": challenge}
    return await _complete_login(db, response, user)


async def _record_activity(db: AsyncSession, user: User) -> None:
    user.last_active_at = datetime.datetime.now(datetime.timezone.utc)
    await db.commit()
    await db.refresh(user)


async def _complete_login(db: AsyncSession, response: Response, user: User) -> Dict[str, Any]:
    await clear_limit("login_account", str(user.id))
    await _record_activity(db, user)
    access_tok = start_session(response, user)
    _, perms = await get_effective_role_and_permissions(db, user)
    teams = await _load_user_teams(db, user.id)
    related_names = await _load_related_user_names(db, user)
    return {
        "status": "success",
        "access_token": access_tok,
        "user": _serialize_user_profile(user, perms, teams, related_names),
    }


@router.post("/login/2fa", dependencies=[_auth_limit("auth_login")])
async def login_second_factor(payload: TwoFactorLoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    """Second sign-in step: an authenticator code or an unused recovery code."""
    expired = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Your sign-in expired. Please start again.")
    try:
        claims = decode_token(payload.challenge_token)
        user_id = uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError):
        raise expired
    if claims["type"] != "2fa_challenge":
        raise expired
    await enforce_limit(
        "2fa_account", str(user_id), settings.RATE_LIMIT_LOGIN_PER_ACCOUNT, settings.LOGIN_LOCKOUT_WINDOW_SECONDS
    )
    user = (await db.execute(select(User).where(User.id == user_id).with_for_update())).scalar_one_or_none()
    if not user or not user.is_active or not user.totp_enabled or claims.get("ver") != user.token_version:
        raise expired

    method = two_factor.use_code(user, payload.code)
    if not method:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="That code is not valid")
    if method == "recovery":
        await record_audit(
            db,
            actor=user,
            action="user.recovery_code_used",
            entity_type="user",
            entity_id=str(user.id),
            what_changed=f"'{user.name}' signed in with a recovery code ({len(user.recovery_code_hashes)} left)",
        )
    await db.commit()
    await clear_limit("2fa_account", str(user.id))
    return await _complete_login(db, response, user)


@router.post("/refresh", dependencies=[_auth_limit("auth_refresh")])
async def refresh_session(
    response: Response,
    refresh_token: Optional[str] = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
):
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token missing")
    try:
        payload = decode_token(refresh_token)
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    if payload.get("type") != "refresh" or await is_token_revoked(payload["jti"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session revoked")

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user or not user.is_active or payload.get("ver", 0) != user.token_version:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    remaining = int(payload["exp"] - datetime.datetime.now(datetime.timezone.utc).timestamp())
    if not await consume_refresh_jti(payload["jti"], remaining):
        # A rotated token came back: assume it was stolen and end every session of this user
        user.token_version += 1
        await record_audit(
            db,
            actor=user,
            action="user.refresh_token_replayed",
            entity_type="user",
            entity_id=str(user.id),
            what_changed=f"Signed '{user.name}' out everywhere after a used refresh token was presented again",
        )
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session revoked")

    await _record_activity(db, user)
    return {"status": "success", "access_token": start_session(response, user)}


@router.post("/logout")
async def logout(
    response: Response,
    access_token: Optional[str] = Cookie(default=None),
    refresh_token: Optional[str] = Cookie(default=None),
    authorization: Optional[str] = Header(default=None),
):
    scheme, _, bearer = (authorization or "").partition(" ")
    for tok in (access_token, refresh_token, bearer.strip() if scheme.lower() == "bearer" else None):
        if not tok:
            continue
        try:
            p = decode_token(tok)
        except jwt.PyJWTError:
            continue
        ttl = int(p["exp"] - datetime.datetime.now(datetime.timezone.utc).timestamp())
        await revoke_token_jti(p["jti"], ttl)
    for cookie in ("access_token", "refresh_token"):
        response.delete_cookie(cookie, httponly=True, samesite="lax", secure=settings.effective_cookie_secure)
    return {"status": "success"}


@router.post("/forgot-password", dependencies=[_auth_limit("auth_forgot")])
async def forgot_password(payload: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)):
    """Emails a single-use reset link. The answer never reveals whether the account exists."""
    clean_email = str(payload.email).lower().strip()
    await enforce_limit("forgot_account", clean_email, settings.RATE_LIMIT_PASSWORD_RESET_PER_HOUR, 3600)
    user = (await db.execute(select(User).where(User.email == clean_email))).scalar_one_or_none()
    if user and user.is_active:
        token, _ = create_token(
            subject=str(user.id),
            token_type="password_reset",
            expires_delta=datetime.timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES),
            extra_claims={"ver": user.token_version},
        )
        # The token sits in the URL fragment, which browsers never send to servers or in Referer
        link = f"{settings.FRONTEND_BASE_URL}/reset-password#token={token}"
        await email_dispatcher.dispatch_and_log(
            db,
            project_id=None,
            ticket_id=None,
            event_type="password_reset",
            to_emails=[user.email],
            cc_emails=[],
            subject="Reset your Opsdesk password",
            body_text=(
                f"Hello {user.name},\n\nUse this link to choose a new password. It works once and expires in "
                f"{settings.PASSWORD_RESET_EXPIRE_MINUTES} minutes:\n\n{link}\n\n"
                "If you did not request this, you can ignore this email."
            ),
            skip_dedup=True,
        )
        await db.commit()
    return {"status": "success", "message": "If that account exists, a reset link has been sent."}


@router.post("/reset-password", dependencies=[_auth_limit("auth_reset")])
async def reset_password(payload: ResetPasswordRequest, db: AsyncSession = Depends(get_db)):
    invalid = HTTPException(status_code=400, detail="This reset link is invalid or has expired")
    try:
        claims = decode_token(payload.token)
        user_id = uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError):
        raise invalid
    # Row lock + version check make the link strictly single use
    user = (await db.execute(select(User).where(User.id == user_id).with_for_update())).scalar_one_or_none()
    if (
        claims.get("type") != "password_reset"
        or not user
        or not user.is_active
        or claims.get("ver") != user.token_version
    ):
        raise invalid

    user.password_hash = await hash_password_async(payload.new_password)
    user.token_version += 1
    user.email_verified = True  # the reset link reached this inbox
    await record_audit(
        db,
        actor=user,
        action="user.password_reset",
        entity_type="user",
        entity_id=str(user.id),
        what_changed=f"User '{user.name}' reset their password by email",
    )
    await db.commit()
    await clear_limit("login_account", str(user.id))
    return {"status": "success", "message": "Password updated. You can sign in now."}


@router.get("/me")
async def get_me(user: User = Depends(get_session_user), db: AsyncSession = Depends(get_db)):
    _, perms = await get_effective_role_and_permissions(db, user)
    teams = await _load_user_teams(db, user.id)
    related_names = await _load_related_user_names(db, user)
    return {"user": _serialize_user_profile(user, perms, teams, related_names)}


@router.patch("/profile")
async def update_my_profile(
    payload: ProfileUpdate,
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    changed_fields: List[str] = []
    email_pending: Optional[str] = None

    if payload.name is not None:
        clean_name = payload.name.strip()
        if len(clean_name) < 2:
            raise HTTPException(status_code=400, detail="Name must be at least 2 characters")
        if clean_name != user.name:
            user.name = clean_name
            changed_fields.append("name")
            if payload.initials is None:
                parts = clean_name.split()
                user.initials = "".join(p[0] for p in parts).upper()[:2] or "US"

    if payload.username is not None:
        clean_uname = _clean_username(payload.username)
        if clean_uname != (user.username or "").lower():
            dup_u = (
                await db.execute(
                    select(User.id).where(func.lower(User.username) == clean_uname, User.id != user.id)
                )
            ).scalar_one_or_none()
            if dup_u:
                raise HTTPException(status_code=400, detail=f"Username '{clean_uname}' is already taken")
            user.username = clean_uname
            changed_fields.append("username")

    if payload.email is not None:
        clean_email = str(payload.email).lower().strip()
        if clean_email != user.email:
            # The email receives password resets, so changing it needs the same proof as the password
            await enforce_limit("email_change", str(user.id), settings.RATE_LIMIT_LOGIN_PER_ACCOUNT, 900)
            if not payload.current_password or not await verify_password_async(
                payload.current_password, user.password_hash
            ):
                raise HTTPException(status_code=400, detail="Enter your current password to change your email")
            dup_e = (
                await db.execute(select(User.id).where(User.email == clean_email, User.id != user.id))
            ).scalar_one_or_none()
            if dup_e:
                raise HTTPException(status_code=400, detail=f"Email '{clean_email}' is already registered")
            if settings.email_verification_required:
                # Applied by /verify-email, so a typo cannot lock the user out
                await _send_verification(db, user, clean_email)
                email_pending = clean_email
            else:
                await _notify_old_address(db, user, clean_email)
                user.email = clean_email
                user.token_version += 1  # signs out every other device
                changed_fields.append("email")

    if payload.initials is not None:
        clean_initials = payload.initials.strip().upper()[:4]
        if not clean_initials:
            raise HTTPException(status_code=400, detail="Initials cannot be empty")
        if clean_initials != user.initials:
            user.initials = clean_initials
            changed_fields.append("initials")

    if payload.shift is not None:
        clean_shift = payload.shift.strip()
        if clean_shift and clean_shift != user.shift:
            user.shift = clean_shift
            changed_fields.append("shift")

    if payload.availability is not None and payload.availability != user.availability:
        user.availability = payload.availability
        changed_fields.append(f"availability: {AVAILABILITIES[payload.availability]}")

    if payload.backup_assignee_id is not None:
        if payload.backup_assignee_id == "":
            if user.backup_assignee_id is not None:
                user.backup_assignee_id = None
                changed_fields.append("no backup person")
        else:
            try:
                backup_uuid = uuid.UUID(payload.backup_assignee_id)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="Invalid backup assignee ID") from exc
            if backup_uuid == user.id:
                raise HTTPException(status_code=400, detail="Cannot select yourself as backup assignee")
            if user.role.dashboard_archetype == "client":
                raise HTTPException(status_code=403, detail="Client accounts have no backup assignee")
            await validate_assignee(db, backup_uuid)
            if user.backup_assignee_id != backup_uuid:
                user.backup_assignee_id = backup_uuid
                changed_fields.append("backup_assignee")

    prefs = dict(user.preferences or {})
    profile_meta = dict(prefs.get("profile") or {})

    for key in ("job_title", "phone", "timezone", "status_note"):
        val = getattr(payload, key)
        if val is not None:
            cleaned = val.strip()
            if profile_meta.get(key, "") != cleaned:
                profile_meta[key] = cleaned
                changed_fields.append(key)

    prefs["profile"] = profile_meta
    if payload.theme is not None:
        prefs["theme"] = payload.theme
    if payload.notify_on_assign is not None:
        prefs["notify_on_assign"] = payload.notify_on_assign
    if payload.notify_on_status_change is not None:
        prefs["notify_on_status_change"] = payload.notify_on_status_change
    user.preferences = prefs

    if changed_fields:
        await record_audit(
            db,
            actor=user,
            action="user.profile_updated",
            entity_type="user",
            entity_id=str(user.id),
            what_changed=f"Updated own profile ({field_names(changed_fields)})",
        )

    await db.commit()
    await db.refresh(user)
    if "email" in changed_fields:
        start_session(response, user)
    _, perms = await get_effective_role_and_permissions(db, user)
    teams = await _load_user_teams(db, user.id)
    related_names = await _load_related_user_names(db, user)
    return {
        "status": "success",
        "email_pending": email_pending,
        "user": _serialize_user_profile(user, perms, teams, related_names),
    }


@router.post("/change-password", dependencies=[_auth_limit("auth_change_password")])
async def change_my_password(
    payload: ChangePasswordRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await verify_password_async(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=400, detail="New password must differ from current password")

    user.password_hash = await hash_password_async(payload.new_password)
    user.token_version += 1  # signs out every other device
    await record_audit(
        db,
        actor=user,
        action="user.password_changed",
        entity_type="user",
        entity_id=str(user.id),
        what_changed=f"User '{user.name}' changed their account password",
    )
    await db.commit()
    await db.refresh(user)
    start_session(response, user)
    return {"status": "success", "message": "Password updated successfully"}


@router.patch("/preferences")
async def update_preferences(
    payload: PreferencesUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    prefs = dict(user.preferences or {})
    if payload.theme in ("dark", "light"):
        prefs["theme"] = payload.theme
    if payload.column_filters is not None:
        cf = dict(prefs.get("column_filters") or {})
        cf.update(payload.column_filters)
        if len(cf) > MAX_COLUMN_FILTERS:
            raise HTTPException(status_code=400, detail="Too many saved column filters")
        prefs["column_filters"] = cf
    user.preferences = prefs
    if payload.availability in AVAILABILITIES:
        user.availability = payload.availability
    await db.commit()
    return {"status": "success", "preferences": user.preferences, "availability": user.availability}
