"""Единая блокировка операций, изменяющих состояние аудитории."""

from collections.abc import AsyncIterator
from fastapi import Depends

from app.api.errors import ApiError
from app.deps import ClassroomContext
from app.security.classroom_access import require_classroom
from app.mode_engine.exceptions import EngineError


async def mutation_guard(room: ClassroomContext = Depends(require_classroom)) -> AsyncIterator[None]:
    try:
        async with room.engine.exclusive_mutation():
            yield
    except EngineError as exc:
        raise ApiError(exc.code, message=exc.message, details=exc.details) from exc
