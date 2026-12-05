"""Управление учётными записями преподавателей/операторов (роль admin).

Пароли хранятся только scrypt-хэшем; временный пароль возвращается один раз
в ответе на создание/сброс. Удаление и отключение отзывают сессии панели.
"""

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import ApiError
from app.config import settings
from app.security.accounts import (
    build_account,
    find_account,
    generate_temporary_password,
    is_valid_email,
    normalize_email,
)
from app.security.internal_auth import (
    InternalUser,
    get_current_internal_user,
    require_roles,
    revoke_panel_sessions,
)
from app.security.passwords import hash_password
from app.storage.db import get_session
from app.storage.models import TeacherAccountORM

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


class UpdateUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=128)
    panel_role: PanelRole | None = None
    yandex_enabled: bool | None = None
    active: bool | None = None


def _serialize(account: TeacherAccountORM) -> dict[str, Any]:
    return {
        "id": account.id,
        "email": account.email,
        "display_name": account.display_name,
        "panel_role": account.panel_role,
        "yandex_enabled": account.yandex_enabled,
        "active": account.active,
        "created_at": account.created_at.isoformat() if account.created_at else None,
    }


async def _get_account(session: AsyncSession, user_id: str) -> TeacherAccountORM:
    account = await session.get(TeacherAccountORM, user_id)
    if account is None:
        raise ApiError("not_found", "Учётная запись не найдена.")
    return account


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
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    email = normalize_email(body.email)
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
        created_at=datetime.now(timezone.utc),
    )
    session.add(account)
    await session.commit()
    await session.refresh(account)
    return {**_serialize(account), "temporary_password": temporary_password}


@router.patch("/users/{userId}")
async def update_user(
    userId: str,
    body: UpdateUserBody,
    user: InternalUser = Depends(get_current_internal_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    account = await _get_account(session, userId)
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
    await session.commit()
    if deactivated:
        await revoke_panel_sessions(session, account.email)
    return _serialize(account)


@router.post("/users/{userId}/password")
async def reset_password(
    userId: str,
    user: InternalUser = Depends(get_current_internal_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    account = await _get_account(session, userId)
    temporary_password = generate_temporary_password()
    account.password_hash = hash_password(temporary_password)
    await session.commit()
    # Сброс пароля — обычно реакция на утерю/компрометацию: закрываем сессии,
    # кроме собственной учётной записи администратора.
    if account.email != user.email:
        await revoke_panel_sessions(session, account.email)
    return {"id": account.id, "temporary_password": temporary_password}


@router.delete("/users/{userId}", status_code=204)
async def delete_user(
    userId: str,
    user: InternalUser = Depends(get_current_internal_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    account = await _get_account(session, userId)
    if account.email == user.email:
        raise ApiError("invalid_value", "Нельзя удалить собственную учётную запись.")
    email = account.email
    await session.delete(account)
    await session.commit()
    await revoke_panel_sessions(session, email)
