"""Composition root: an independent adapter/engine/repository per classroom."""

from dataclasses import dataclass

from app.classroom_core.catalog import CLASSROOM_NAMES, DEFAULT_CLASSROOM_ID
from app.device_adapter.in_memory import InMemoryAdapter, in_memory_adapter
from app.mode_engine.engine import ClassroomEngine
from app.storage.run_repository import RunRepository

run_repository = RunRepository()


@dataclass(frozen=True)
class ClassroomContext:
    id: str
    name: str
    adapter: InMemoryAdapter
    engine: ClassroomEngine
    repository: RunRepository


classrooms = {}
for classroom_id, name in CLASSROOM_NAMES.items():
    adapter = in_memory_adapter if classroom_id == DEFAULT_CLASSROOM_ID else InMemoryAdapter()
    repository = RunRepository(classroom_id=classroom_id)
    classrooms[classroom_id] = ClassroomContext(
        classroom_id, name, adapter,
        ClassroomEngine(adapter, repository=repository), repository,
    )

# Compatibility for existing integrations/tests of the original classroom.
engine = classrooms[DEFAULT_CLASSROOM_ID].engine

__all__ = ["ClassroomContext", "classrooms", "engine", "in_memory_adapter", "run_repository"]
