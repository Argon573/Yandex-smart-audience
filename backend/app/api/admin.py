"""Управление учётными записями и каталогом аудиторий (роль admin).

Пароли хранятся только scrypt-хэшем; временный пароль возвращается один раз
в ответе на создание/сброс. Удаление и отключение отзывают сессии панели.
Созданные аудитории сохраняются в БД и получают отдельный runtime-симулятор.
"""

import asyncio
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import ApiError
from app.config import settings
from app.deps import build_classroom_context, classrooms
from app.observability.audit import audit_request, commit_with_audit
from app.security.accounts import (
    build_account,
    find_account,
    generate_temporary_password,
    is_valid_email,
    normalize_email,
)
from app.security.classroom_access import validate_classroom_ids
from app.security.internal_auth import (
    InternalUser,
    get_current_internal_user,
    require_roles,
    revoke_panel_sessions,
)
from app.security.passwords import hash_password
from app.storage.db import get_session
from app.storage.models import (
    AuditEventORM,
    ClassroomORM,
    OAuthGrantORM,
    TeacherAccountORM,
)

require_admin = require_roles("admin")

router = APIRouter(
    prefix="/api/v1/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)

PanelRole = Literal["teacher", "operator", "admin"]


class CreateUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(default="", max_length=128)
    panel_role: PanelRole = "teacher"
    yandex_enabled: bool = False
    classroom_ids: list[str] = Field(default_factory=list, max_length=200)


class UpdateUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=128)
    panel_role: PanelRole | None = None
    yandex_enabled: bool | None = None
    active: bool | None = None
    classroom_ids: list[str] | None = Field(default=None, max_length=200)


class CreateClassroomBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)


def _classroom_registry_lock(request: Request) -> asyncio.Lock:
    """Serialize catalog creation without binding a global lock to one event loop."""
    loop = asyncio.get_running_loop()
    current = getattr(request.app.state, "classroom_registry_lock", None)
    if current is None or current[0] is not loop:
        current = (loop, asyncio.Lock())
        request.app.state.classroom_registry_lock = current
    return current[1]


async def _classroom_name_exists(session: AsyncSession, normalized: str) -> bool:
    if any(room.name.strip().casefold() == normalized for room in classrooms.values()):
        return True
    stored_names = await session.scalars(select(ClassroomORM.name))
    return any(name.strip().casefold() == normalized for name in stored_names)


def _serialize(account: TeacherAccountORM) -> dict[str, Any]:
    return {
        "id": account.id,
        "email": account.email,
        "display_name": account.display_name,
        "panel_role": account.panel_role,
        "yandex_enabled": account.yandex_enabled,
        "active": account.active,
        "classroom_ids": list(account.classroom_ids or []),
        "created_at": account.created_at.isoformat() if account.created_at else None,
    }


async def _get_account(session: AsyncSession, user_id: str) -> TeacherAccountORM:
    account = await session.get(TeacherAccountORM, user_id)
    if account is None:
        raise ApiError("not_found", "Учётная запись не найдена.")
    return account


@router.post("/classrooms", status_code=201)
async def create_classroom(
    body: CreateClassroomBody,
    request: Request,
    user: InternalUser = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Create a persisted simulator-backed classroom with no implicit access grants."""
    name = " ".join(body.name.split())
    if not 2 <= len(name) <= 80:
        raise ApiError("invalid_value", "Название аудитории должно содержать от 2 до 80 символов.")
    normalized = name.casefold()
    async with _classroom_registry_lock(request):
        if await _classroom_name_exists(session, normalized):
            raise ApiError("already_exists", "Аудитория с таким названием уже существует.")
        classroom_id = str(uuid4())
        context = build_classroom_context(classroom_id, name)
        session.add(ClassroomORM(
            id=classroom_id,
            name=name,
            adapter_kind="simulator",
            created_at=datetime.now(UTC),
            created_by=user.email,
        ))
        audit_request(
            request, action="classroom.created", target_type="classroom",
            target_id=classroom_id, name=name, adapter_kind="simulator",
        )
        try:
            await commit_with_audit(session, request, status_code=201)
        except IntegrityError as exc:
            await session.rollback()
            raise ApiError("already_exists", "Аудитория с таким названием уже существует.") from exc
        classrooms[classroom_id] = context
    states = await context.adapter.read()
    return {
        "id": classroom_id,
        "name": name,
        "state_version": sum(item.state_version for item in states.values()),
    }


@router.get("/users")
async def list_users(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    total = (
        await session.scalar(select(func.count()).select_from(TeacherAccountORM))
    ) or 0
    rows = (
        await session.scalars(
            select(TeacherAccountORM)
            .order_by(TeacherAccountORM.created_at, TeacherAccountORM.email)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return {
        "items": [_serialize(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/users", status_code=201)
async def create_user(
    body: CreateUserBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    email = normalize_email(body.email)
    classroom_ids = validate_classroom_ids(body.classroom_ids)
    audit_request(request, target_type="user", target_id=email, email=email,
                  panel_role=body.panel_role, yandex_enabled=body.yandex_enabled)
    if not is_valid_email(email):
        raise ApiError("invalid_value", "Некорректный email учётной записи.")
    if email == normalize_email(settings.APP_DEMO_EMAIL):
        raise ApiError(
            "invalid_value",
            "Это email bootstrap-администратора, он хранится в настройках сервера.",
        )
    if await find_account(session, email) is not None:
        raise ApiError("already_exists", "Учётная запись с таким email уже существует.")

    temporary_password = generate_temporary_password()
    account = build_account(
        email=email,
        display_name=body.display_name,
        panel_role=body.panel_role,
        yandex_enabled=body.yandex_enabled,
        password=temporary_password,
        created_at=datetime.now(UTC),
    )
    session.add(account)
    account.classroom_ids = classroom_ids
    audit_request(request, target_id=account.id, after=_serialize(account))
    await commit_with_audit(session, request, status_code=201)
    await session.refresh(account)
    return {**_serialize(account), "temporary_password": temporary_password}


@router.patch("/users/{userId}")
async def update_user(
    userId: str,
    body: UpdateUserBody,
    request: Request,
    user: InternalUser = Depends(get_current_internal_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    account = await _get_account(session, userId)
    before = _serialize(account)
    audit_request(request, before=before)
    if body.classroom_ids is not None:
        account.classroom_ids = validate_classroom_ids(body.classroom_ids)
    if body.display_name is not None:
        account.display_name = body.display_name.strip()
    if body.panel_role is not None:
        account.panel_role = body.panel_role
    if body.yandex_enabled is not None:
        account.yandex_enabled = body.yandex_enabled
    deactivated = False
    if body.active is not None and body.active != account.active:
        if not body.active and account.email == user.email:
            raise ApiError("invalid_value", "Нельзя отключить собственную учётную запись.")
        account.active = body.active
        deactivated = not body.active
    if deactivated:
        await revoke_panel_sessions(session, account.email, commit=False)
    if deactivated or body.yandex_enabled is False:
        await _revoke_yandex(session, account.email)
    after = _serialize(account)
    audit_request(request, after=after,
                  changed_fields=[key for key in before if before[key] != after[key]],
                  sessions_revoked=deactivated)
    await commit_with_audit(session, request)
    return _serialize(account)


@router.post("/users/{userId}/password")
async def reset_password(
    userId: str,
    request: Request,
    user: InternalUser = Depends(get_current_internal_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    account = await _get_account(session, userId)
    audit_request(request, email=account.email, sessions_revoked=account.email != user.email)
    temporary_password = generate_temporary_password()
    account.password_hash = hash_password(temporary_password)
    # Сброс пароля — обычно реакция на утерю/компрометацию: закрываем сессии,
    # кроме собственной учётной записи администратора.
    if account.email != user.email:
        await revoke_panel_sessions(session, account.email, commit=False)
    await commit_with_audit(session, request)
    return {"id": account.id, "temporary_password": temporary_password}


@router.delete("/users/{userId}", status_code=204)
async def delete_user(
    userId: str,
    request: Request,
    user: InternalUser = Depends(get_current_internal_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    account = await _get_account(session, userId)
    audit_request(request, before=_serialize(account))
    if account.email == user.email:
        raise ApiError("invalid_value", "Нельзя удалить собственную учётную запись.")
    email = account.email
    await session.delete(account)
    await revoke_panel_sessions(session, email, commit=False)
    await _revoke_yandex(session, email)
    audit_request(request, sessions_revoked=True)
    await commit_with_audit(session, request, status_code=204)


async def _revoke_yandex(session: AsyncSession, email: str) -> None:
    await session.execute(update(OAuthGrantORM).where(
        OAuthGrantORM.user_id == email,
        OAuthGrantORM.kind.in_(("code", "consent", "access", "refresh")),
    ).values(revoked=True))


@router.get("/audit")
async def list_audit(
    actor: str | None = Query(default=None, max_length=254),
    action: str | None = Query(default=None, max_length=96),
    target: str | None = Query(default=None, max_length=254),
    outcome: Literal["success", "failure"] | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Read-only audit, newest first. Datetimes without an offset mean UTC."""
    since = since.replace(tzinfo=since.tzinfo or UTC).astimezone(UTC) if since else None
    until = until.replace(tzinfo=until.tzinfo or UTC).astimezone(UTC) if until else None
    if since and until and since > until:
        raise ApiError("invalid_value", "Начало периода должно быть не позже конца.")
    filters = []
    for column, value in ((AuditEventORM.actor_id, actor), (AuditEventORM.action, action),
                          (AuditEventORM.target_id, target), (AuditEventORM.outcome, outcome)):
        if value is not None:
            filters.append(column == value)
    if since:
        filters.append(AuditEventORM.occurred_at >= since)
    if until:
        filters.append(AuditEventORM.occurred_at <= until)
    total = await session.scalar(select(func.count()).select_from(AuditEventORM).where(*filters)) or 0
    rows = (await session.scalars(
        select(AuditEventORM).where(*filters)
        .order_by(AuditEventORM.occurred_at.desc(), AuditEventORM.id.desc())
        .limit(limit).offset(offset)
    )).all()
    return {
        "items": [{
            "id": row.id,
            "occurred_at": row.occurred_at.replace(tzinfo=row.occurred_at.tzinfo or UTC).isoformat(),
            **{name: getattr(row, name) for name in (
                "actor_type", "actor_id", "actor_name", "actor_role", "action", "target_type",
                "target_id", "outcome", "http_method", "path", "status_code", "request_id",
                "client_ip", "duration_ms", "details",
            )},
        } for row in rows],
        "total": total, "limit": limit, "offset": offset,
    }
