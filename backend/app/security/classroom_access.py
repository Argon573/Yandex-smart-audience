"""Server-side classroom authorization for panel and voice identities."""

from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import ApiError
from app.classroom_core.catalog import DEFAULT_CLASSROOM_ID
from app.config import settings
from app.deps import ClassroomContext, classrooms
from app.security.accounts import find_account
from app.security.internal_auth import InternalUser, get_current_internal_user
from app.storage.db import get_session
from app.storage.models import OAuthGrantORM
from app.observability.audit import audit_request


def validate_classroom_ids(ids: list[str]) -> list[str]:
    if len(ids) != len(set(ids)) or any(item not in classrooms for item in ids):
        raise ApiError("invalid_value", "Неизвестные или повторяющиеся аудитории.")
    return list(ids)


async def panel_classroom_ids(user: InternalUser, session: AsyncSession) -> list[str]:
    if user.role == "admin":
        return list(classrooms)
    account = await find_account(session, user.email)
    ids = account.classroom_ids if account is not None else [DEFAULT_CLASSROOM_ID]
    return [item for item in classrooms if item in ids]


async def yandex_classroom_ids(user_id: str, session: AsyncSession) -> list[str]:
    account = await find_account(session, user_id)
    if account is not None:
        if not account.active or not account.yandex_enabled:
            return []
        return list(classrooms) if account.panel_role == "admin" else [
            item for item in classrooms if item in account.classroom_ids
        ]
    if user_id == settings.YANDEX_DEMO_EMAIL.strip().casefold():
        return [DEFAULT_CLASSROOM_ID]
    return []


async def provider_classroom_ids(grant: OAuthGrantORM, session: AsyncSession) -> list[str]:
    selected = grant.classroom_ids if grant.classroom_ids is not None else [DEFAULT_CLASSROOM_ID]
    allowed = await yandex_classroom_ids(grant.user_id, session)
    return [item for item in allowed if item in selected]


async def check_classroom_access(
    classroom_id: str, user: InternalUser, session: AsyncSession,
) -> ClassroomContext:
    if classroom_id not in classrooms:
        raise ApiError("not_found", "Аудитория не найдена.")
    if classroom_id not in await panel_classroom_ids(user, session):
        raise ApiError("forbidden", "Нет доступа к этой аудитории.")
    return classrooms[classroom_id]


async def require_classroom(
    request: Request,
    classroom_id: str | None = Query(default=None, description="Для старых маршрутов без classroomId; по умолчанию аудитория 301."),
    user: InternalUser = Depends(get_current_internal_user),
    session: AsyncSession = Depends(get_session),
) -> ClassroomContext:
    path_classroom_id = request.path_params.get("classroomId")
    classroom_id = path_classroom_id or classroom_id
    # Legacy fault URL has no classroom. Resolve its owner before taking a lock.
    if path_classroom_id is None and "faultId" in request.path_params:
        fault_id = request.path_params["faultId"]
        classroom_id = next((
            room.id for room in classrooms.values()
            if any(fault.id == fault_id for fault in room.adapter.list_faults(include_inactive=True))
        ), classroom_id or DEFAULT_CLASSROOM_ID)
    classroom_id = classroom_id or DEFAULT_CLASSROOM_ID
    audit_request(request, classroom_id=classroom_id)
    return await check_classroom_access(classroom_id, user, session)
