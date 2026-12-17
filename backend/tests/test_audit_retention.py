"""Retention boundaries, batching and application worker on isolated SQLite."""

import asyncio
import threading
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import event, select

from app.classroom_core.catalog import DEFAULT_CLASSROOM_ID
from app.config import Settings, settings
from app.main import app
from app.observability import audit_retention
from app.storage.db import SessionLocal, engine
from app.storage.models import (
    AuditEventORM,
    ClassroomORM,
    OAuthGrantORM,
    RunORM,
    RunStepORM,
    TeacherAccountORM,
)


def _audit_event(request_id: str, occurred_at: datetime) -> AuditEventORM:
    return AuditEventORM(
        occurred_at=occurred_at, actor_type="anonymous", action="auth.login",
        outcome="failure", http_method="POST", path="/api/v1/auth/login",
        status_code=401, request_id=request_id, client_ip="127.0.0.1",
        duration_ms=2, details={"error_code": "unauthorized"},
    )


@pytest.mark.parametrize("days", [7, 30])
def test_retention_keeps_exact_boundary_and_other_tables(monkeypatch, days: int) -> None:
    monkeypatch.setattr(settings, "AUDIT_RETENTION_DAYS", days)
    now = datetime(2026, 12, 7, 12, tzinfo=UTC)
    cutoff = now - timedelta(days=days)

    async def check() -> None:
        async with SessionLocal() as session:
            session.add_all([
                _audit_event("expired", cutoff - timedelta(microseconds=1)),
                _audit_event("boundary", cutoff),
                _audit_event("recent", cutoff + timedelta(microseconds=1)),
                _audit_event("future", now + timedelta(days=1)),
                TeacherAccountORM(
                    id="retained-account", email="retained@example.test", password_hash="unused-test-hash",
                    created_at=cutoff - timedelta(days=100),
                ),
                OAuthGrantORM(
                    token_hash="retained-grant", kind="app_access", family_id="retained-family",
                    client_id="test-client", user_id="retained@example.test", scope="role:teacher",
                    created_at=cutoff - timedelta(days=100), expires_at=now + timedelta(days=1),
                ),
                ClassroomORM(
                    id="retained-classroom", name="Аудитория для retention", adapter_kind="simulator",
                    created_at=cutoff - timedelta(days=100), created_by="test",
                ),
                RunORM(
                    id="retained-run", mode_id="arrival", classroom_id=DEFAULT_CLASSROOM_ID,
                    status="applied", created_at=cutoff - timedelta(days=100),
                    steps=[RunStepORM(sequence=1, device_id="D01", status="applied")],
                ),
            ])
            await session.commit()

        assert await audit_retention.delete_expired_audit_events(now=now) == 1
        assert await audit_retention.delete_expired_audit_events(now=now) == 0
        async with SessionLocal() as session:
            remaining = set(await session.scalars(select(AuditEventORM.request_id)))
            assert remaining == {"boundary", "recent", "future"}
            assert await session.get(TeacherAccountORM, "retained-account") is not None
            assert await session.get(OAuthGrantORM, "retained-grant") is not None
            assert await session.get(ClassroomORM, "retained-classroom") is not None
            run = await session.get(RunORM, "retained-run")
            assert run is not None and len(run.steps) == 1

    asyncio.run(check())


def test_retention_deletes_large_backlog_in_bounded_transactions() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(days=settings.AUDIT_RETENTION_DAYS + 1)
    deleted_per_statement = []

    def record_delete(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("DELETE FROM audit_events"):
            deleted_per_statement.append(cursor.rowcount)

    async def check() -> None:
        async with SessionLocal() as session:
            session.add_all([_audit_event(f"old-{index}", old) for index in range(1203)])
            session.add(_audit_event("recent", now))
            await session.commit()
        event.listen(engine.sync_engine, "after_cursor_execute", record_delete)
        try:
            assert await audit_retention.delete_expired_audit_events(now=now) == 1203
        finally:
            event.remove(engine.sync_engine, "after_cursor_execute", record_delete)
        assert deleted_per_statement == [500, 500, 203]
        async with SessionLocal() as session:
            assert list(await session.scalars(select(AuditEventORM.request_id))) == ["recent"]

    asyncio.run(check())


def test_application_starts_cleanup_without_waiting_for_next_day(monkeypatch) -> None:
    now = datetime.now(UTC)
    completed = threading.Event()
    cleanup = audit_retention.delete_expired_audit_events
    deleted_counts = []

    async def seed() -> None:
        async with SessionLocal() as session:
            session.add_all([
                _audit_event("startup-old", now - timedelta(days=31)),
                _audit_event("startup-recent", now),
            ])
            await session.commit()

    async def observed_cleanup() -> int:
        deleted = await cleanup()
        deleted_counts.append(deleted)
        completed.set()
        return deleted

    asyncio.run(seed())
    monkeypatch.setattr(audit_retention, "delete_expired_audit_events", observed_cleanup)
    with TestClient(app) as client:
        assert completed.wait(timeout=2), "Startup cleanup did not run"
        assert deleted_counts == [1]
        assert client.get("/admin").status_code == 200

    async def check() -> None:
        async with SessionLocal() as session:
            ids = set(await session.scalars(select(AuditEventORM.request_id)))
            assert "startup-old" not in ids
            assert "startup-recent" in ids

    asyncio.run(check())


def test_worker_retries_after_error_and_stops_on_shutdown(monkeypatch, caplog) -> None:
    monkeypatch.setattr(audit_retention, "CLEANUP_INTERVAL_SECONDS", 0)
    calls = []

    async def check() -> None:
        recovered = asyncio.Event()

        async def flaky_cleanup() -> int:
            calls.append(True)
            if len(calls) == 1:
                raise RuntimeError("temporary test database failure")
            recovered.set()
            return 3

        monkeypatch.setattr(audit_retention, "delete_expired_audit_events", flaky_cleanup)
        async with audit_retention.audit_retention_worker():
            await asyncio.wait_for(recovered.wait(), timeout=1)
        assert not any(task.get_name() == "audit-retention" for task in asyncio.all_tasks())

    asyncio.run(check())
    assert len(calls) >= 2
    assert "AUDIT CLEANUP FAILED" in caplog.text


def test_shutdown_cancels_in_progress_cleanup(monkeypatch) -> None:
    async def check() -> None:
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def blocked_cleanup() -> int:
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
            return 0

        monkeypatch.setattr(audit_retention, "delete_expired_audit_events", blocked_cleanup)
        async with audit_retention.audit_retention_worker():
            await asyncio.wait_for(started.wait(), timeout=1)
        assert cancelled.is_set()

    asyncio.run(asyncio.wait_for(check(), timeout=2))


@pytest.mark.parametrize("days", [0, -1, 36501])
def test_retention_setting_rejects_invalid_period(days: int) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, AUDIT_RETENTION_DAYS=days)
