"""Expire audit events in short transactions using a background worker."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.config import settings
from app.storage.db import SessionLocal
from app.storage.models import AuditEventORM

logger = logging.getLogger(__name__)

CLEANUP_INTERVAL_SECONDS = 24 * 60 * 60
DELETE_BATCH_SIZE = 500


async def delete_expired_audit_events(*, now: datetime | None = None) -> int:
    """Keep the exact cutoff and newer events; release the DB after each batch."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=settings.AUDIT_RETENTION_DAYS)
    expired_ids = (
        select(AuditEventORM.id)
        .where(AuditEventORM.occurred_at < cutoff)
        .order_by(AuditEventORM.occurred_at, AuditEventORM.id)
        .limit(DELETE_BATCH_SIZE)
    )
    total = 0
    while True:
        async with SessionLocal() as session:
            result = await session.execute(
                delete(AuditEventORM)
                .where(AuditEventORM.id.in_(expired_ids))
                .execution_options(synchronize_session=False)
            )
            await session.commit()
            deleted = result.rowcount
        total += deleted
        if deleted < DELETE_BATCH_SIZE:
            return total
        await asyncio.sleep(0)


async def _cleanup_loop() -> None:
    while True:
        try:
            deleted = await delete_expired_audit_events()
            if deleted:
                logger.info(
                    "Audit retention removed %d events older than %d days",
                    deleted, settings.AUDIT_RETENTION_DAYS,
                )
        except Exception:
            # A failed cleanup must not prevent startup or stop future attempts.
            logger.exception("AUDIT CLEANUP FAILED")
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)


@asynccontextmanager
async def audit_retention_worker() -> AsyncIterator[None]:
    """Run once at startup, then daily; stop promptly with the application."""
    task = asyncio.create_task(_cleanup_loop(), name="audit-retention")
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
