"""Async SQLAlchemy: engine, session factory, create_all (SQLite/aiosqlite)."""

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.config import settings


class Base(DeclarativeBase):
    """SQLAlchemy declarative base для ORM-моделей storage."""


# NullPool: соединение не переиспользуется между event loop'ами
# (pytest fixture и loop TestClient) — важно для SQLite + aiosqlite в тестах.
engine: AsyncEngine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    poolclass=NullPool,
)

SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_session() -> AsyncSession:
    """DI-фабрика сессий для Depends(get_session)."""
    async with SessionLocal() as session:
        yield session


async def init_db() -> None:
    """Создать таблицы (checkfirst). Вызывается из lifespan при старте."""
    # импорт моделей обязателен, чтобы Base.metadata был заполнен
    from app.storage import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await ensure_oauth_state_column(conn)
        await ensure_classroom_access_columns(conn)


async def ensure_oauth_state_column(connection: AsyncConnection) -> None:
    """Upgrade DBs created before OAuth state binding was added."""
    table_names = await connection.run_sync(
        lambda sync_conn: inspect(sync_conn).get_table_names()
    )
    if "oauth_grants" not in table_names:
        return
    columns = await connection.run_sync(
        lambda sync_conn: {
            column["name"]
            for column in inspect(sync_conn).get_columns("oauth_grants")
        }
    )
    if "state" not in columns:
        await connection.execute(
            text(
                "ALTER TABLE oauth_grants "
                "ADD COLUMN state VARCHAR(1024) NOT NULL DEFAULT ''"
            )
        )


async def ensure_classroom_access_columns(connection: AsyncConnection) -> None:
    """Preserve legacy access to room 301, never grant new rooms implicitly."""
    from app.classroom_core.catalog import DEFAULT_CLASSROOM_ID

    tables = await connection.run_sync(lambda conn: inspect(conn).get_table_names())
    for table, definition in (
        ("teacher_accounts", f"JSON NOT NULL DEFAULT '[\"{DEFAULT_CLASSROOM_ID}\"]'"),
        ("oauth_grants", "JSON"),
    ):
        if table not in tables:
            continue
        columns = await connection.run_sync(
            lambda conn, table=table: {column["name"] for column in inspect(conn).get_columns(table)}
        )
        if "classroom_ids" not in columns:
            await connection.execute(text(f"ALTER TABLE {table} ADD COLUMN classroom_ids {definition}"))
