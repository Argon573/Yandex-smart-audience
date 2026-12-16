"""Composition root: an independent adapter/engine/repository per classroom."""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select

from app.classroom_core.catalog import DEFAULT_CLASSROOM_ID, STARTER_CLASSROOMS
from app.device_adapter.in_memory import InMemoryAdapter, in_memory_adapter
from app.mode_engine.engine import ClassroomEngine
from app.storage.db import SessionLocal
from app.storage.models import ClassroomORM
from app.storage.run_repository import RunRepository

logger = logging.getLogger(__name__)
run_repository = RunRepository()


@dataclass(frozen=True)
class ClassroomContext:
    id: str
    name: str
    adapter: InMemoryAdapter
    engine: ClassroomEngine
    repository: RunRepository


def build_classroom_context(classroom_id: str, name: str) -> ClassroomContext:
    """Build isolated simulator state for one classroom without persistence I/O."""
    adapter = in_memory_adapter if classroom_id == DEFAULT_CLASSROOM_ID else InMemoryAdapter()
    repository = RunRepository(classroom_id=classroom_id)
    return ClassroomContext(
        classroom_id, name, adapter,
        ClassroomEngine(adapter, repository=repository), repository,
    )


classrooms = {
    classroom_id: build_classroom_context(classroom_id, name)
    for classroom_id, name in STARTER_CLASSROOMS.items()
}


async def init_classroom_registry() -> None:
    """Seed starter rooms and load persisted classrooms into the runtime registry."""
    now = datetime.now(timezone.utc)
    async with SessionLocal() as session:
        existing_ids = set(await session.scalars(select(ClassroomORM.id)))
        missing = [
            ClassroomORM(
                id=classroom_id,
                name=name,
                adapter_kind="simulator",
                created_at=now,
                created_by="system",
            )
            for classroom_id, name in STARTER_CLASSROOMS.items()
            if classroom_id not in existing_ids
        ]
        if missing:
            session.add_all(missing)
            await session.commit()
        rows = (
            await session.scalars(
                select(ClassroomORM).order_by(ClassroomORM.created_at, ClassroomORM.id)
            )
        ).all()

    for row in rows:
        current = classrooms.get(row.id)
        if current is not None:
            if current.name != row.name:
                classrooms[row.id] = ClassroomContext(
                    row.id, row.name, current.adapter, current.engine, current.repository
                )
            continue
        if row.adapter_kind != "simulator":
            logger.warning(
                "Skipping classroom %s with unsupported adapter_kind=%s",
                row.id, row.adapter_kind,
            )
            continue
        classrooms[row.id] = build_classroom_context(row.id, row.name)


# Compatibility for existing integrations/tests of the original classroom.
engine = classrooms[DEFAULT_CLASSROOM_ID].engine

__all__ = [
    "ClassroomContext", "build_classroom_context", "classrooms", "engine",
    "in_memory_adapter", "init_classroom_registry", "run_repository",
]
