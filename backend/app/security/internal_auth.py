from __future__ import annotations

import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import uuid4

from fastapi import Depends, Header, Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import ApiError
from app.config import settings
from app.storage.db import get_session
from app.storage.models import OAuthGrantORM, TeacherAccountORM
from app.observability.audit import audit_request, commit_with_audit, set_actor
from app.api.oauth import _as_utc, _hash

INTERNAL_CLIENT_ID = "smart-classroom-internal"
INTERNAL_SCOPE_PREFIX = "role:"
PANEL_ROLES = ("teacher", "operator", "admin")


@dataclass(frozen=True)
class InternalUser:
    id: str
    email: str
    role: str
    family_id: str
    display_name: str = ""


def configured_internal_user(email: str, password: str) -> tuple[str, str] | None:
    expected_email = settings.APP_DEMO_EMAIL.strip().casefold()
    expected_password = settings.APP_DEMO_PASSWORD
    if not expected_email or not expected_password:
        return None
    valid_email = hmac.compare_digest(email.strip().casefold(), expected_email)
    valid_password = hmac.compare_digest(password, expected_password)
    if not (valid_email and valid_password):
        return None
    role = settings.APP_DEMO_ROLE.strip().lower()
    if role not in PANEL_ROLES:
        return None
    return expected_email, role


async def issue_internal_tokens(
    session: AsyncSession,
    email: str,
    role: str,
    *,
    family_id: str | None = None,
    display_name: str | None = None,
    request: Request | None = None,
) -> dict[str, object]:
    now = datetime.now(timezone.utc)
    family_id = family_id or str(uuid4())
    access_token = secrets.token_urlsafe(48)
    refresh_token = secrets.token_urlsafe(48)
    session.add_all(
        [
            OAuthGrantORM(
                token_hash=_hash(access_token),
                kind="app_access",
                family_id=family_id,
                client_id=INTERNAL_CLIENT_ID,
                user_id=email,
                redirect_uri="",
                state="",
                scope=f"{INTERNAL_SCOPE_PREFIX}{role}",
                expires_at=now + timedelta(seconds=settings.ACCESS_TTL),
                revoked=False,
                consumed=False,
                created_at=now,
            ),
            OAuthGrantORM(
                token_hash=_hash(refresh_token),
                kind="app_refresh",
                family_id=family_id,
                client_id=INTERNAL_CLIENT_ID,
                user_id=email,
                redirect_uri="",
                state="",
                scope=f"{INTERNAL_SCOPE_PREFIX}{role}",
                expires_at=now + timedelta(seconds=settings.REFRESH_TTL),
                revoked=False,
                consumed=False,
                created_at=now,
            ),
        ]
    )
    if request is not None:
        audit_request(request, target_type="user", target_id=email, session_id=family_id)
        await commit_with_audit(session, request)
    else:
        await session.commit()
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "expires_in": settings.ACCESS_TTL,
        "user": {
            "id": email,
            "email": email,
            "display_name": display_name or email,
            "role": role,
        },
    }


def _internal_user(
    grant: OAuthGrantORM, account: TeacherAccountORM | None = None
) -> InternalUser:
    # Роль и имя берутся из БД, если учётная запись есть: смена роли или
    # отключение действуют сразу, не дожидаясь истечения access-токена.
    role = (
        account.panel_role
        if account is not None
        else grant.scope.removeprefix(INTERNAL_SCOPE_PREFIX)
    )
    if role not in PANEL_ROLES:
        role = "teacher"
    return InternalUser(
        id=grant.user_id,
        email=grant.user_id,
        role=role,
        family_id=grant.family_id,
        display_name=(account.display_name if account else "") or grant.user_id,
    )


async def get_current_internal_user(
    request: Request,
    authorization: str | None = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_session),
) -> InternalUser:
    scheme, _, raw_token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not raw_token or len(raw_token) > 2048:
        raise ApiError("unauthorized", "Требуется вход в панель аудитории.")
    grant = await session.scalar(
        select(OAuthGrantORM).where(OAuthGrantORM.token_hash == _hash(raw_token))
    )
    if (
        not grant
        or grant.kind != "app_access"
        or grant.client_id != INTERNAL_CLIENT_ID
        or grant.revoked
        or _as_utc(grant.expires_at) <= datetime.now(timezone.utc)
    ):
        raise ApiError("unauthorized", "Сессия истекла. Войдите снова.")
    account = await session.scalar(
        select(TeacherAccountORM).where(TeacherAccountORM.email == grant.user_id)
    )
    if account is not None and not account.active:
        raise ApiError("unauthorized", "Учётная запись отключена. Обратитесь к администратору.")
    user = _internal_user(grant, account)
    set_actor(request, actor_type="panel", actor_id=user.id,
              actor_name=user.display_name, actor_role=user.role)
    audit_request(request, session_id=user.family_id)
    return user


async def require_internal_user(
    _user: InternalUser = Depends(get_current_internal_user),
) -> None:
    return None


def require_roles(*roles: str) -> Callable[..., object]:
    async def dependency(
        user: InternalUser = Depends(get_current_internal_user),
    ) -> InternalUser:
        if user.role not in roles:
            raise ApiError("forbidden", "Недостаточно прав для этой операции.")
        return user

    return dependency


async def rotate_internal_refresh_token(
    session: AsyncSession, raw_token: str, *, request: Request | None = None,
) -> dict[str, object]:
    if not raw_token or len(raw_token) > 2048:
        raise ApiError("unauthorized", "Refresh-токен недействителен.")
    token_hash = _hash(raw_token)
    grant = await session.scalar(
        select(OAuthGrantORM).where(OAuthGrantORM.token_hash == token_hash)
    )
    if (
        not grant
        or grant.kind != "app_refresh"
        or grant.client_id != INTERNAL_CLIENT_ID
    ):
        raise ApiError("unauthorized", "Refresh-токен недействителен.")

    claimed = await session.scalar(
        update(OAuthGrantORM)
        .where(
            OAuthGrantORM.token_hash == token_hash,
            OAuthGrantORM.kind == "app_refresh",
            OAuthGrantORM.client_id == INTERNAL_CLIENT_ID,
            OAuthGrantORM.consumed.is_(False),
            OAuthGrantORM.revoked.is_(False),
            OAuthGrantORM.expires_at > datetime.now(timezone.utc),
        )
        .values(consumed=True)
        .returning(OAuthGrantORM)
        .execution_options(synchronize_session=False, populate_existing=True)
    )
    if not claimed:
        if grant.consumed:
            await session.execute(
                update(OAuthGrantORM)
                .where(OAuthGrantORM.family_id == grant.family_id)
                .values(revoked=True)
            )
            if request is not None:
                audit_request(request, target_type="user", target_id=grant.user_id,
                              outcome="failure", error_code="unauthorized", reason="refresh_replayed",
                              session_id=grant.family_id, sessions_revoked=True)
                await commit_with_audit(session, request, status_code=401)
            else:
                await session.commit()
        raise ApiError("unauthorized", "Refresh-токен недействителен или уже использован.")

    if request is not None:
        set_actor(request, actor_type="panel", actor_id=grant.user_id,
                  actor_role=grant.scope.removeprefix(INTERNAL_SCOPE_PREFIX))
    return await issue_internal_tokens(
        session,
        grant.user_id,
        grant.scope.removeprefix(INTERNAL_SCOPE_PREFIX),
        family_id=grant.family_id,
        request=request,
    )


async def revoke_internal_family(session: AsyncSession, family_id: str, *, request: Request | None = None) -> None:
    await session.execute(
        update(OAuthGrantORM)
        .where(OAuthGrantORM.family_id == family_id)
        .values(revoked=True)
    )
    if request is not None:
        await commit_with_audit(session, request, status_code=204)
    else:
        await session.commit()


async def revoke_panel_sessions(session: AsyncSession, email: str, *, commit: bool = True) -> None:
    """Закрыть все активные сессии панели для учётной записи (удаление/отключение)."""
    await session.execute(
        update(OAuthGrantORM)
        .where(
            OAuthGrantORM.client_id == INTERNAL_CLIENT_ID,
            OAuthGrantORM.user_id == email,
            OAuthGrantORM.kind.in_(("app_access", "app_refresh")),
        )
        .values(revoked=True)
    )
    if commit:
        await session.commit()
