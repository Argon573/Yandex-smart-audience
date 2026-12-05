"""Учётные записи преподавателей/операторов в БД.

Одна учётная запись может давать два независимых доступа:
``panel_role`` — вход в панель управления, ``yandex_enabled`` — привязка
навыка к Алисе через OAuth. Пароль хранится только как scrypt-хэш.
"""

from __future__ import annotations

import secrets
from datetime import datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.security.passwords import hash_password, verify_password
from app.storage.models import TeacherAccountORM

PANEL_ROLES = ("teacher", "operator", "admin")

# Без похожих символов (O/0, l/1), чтобы временный пароль можно было продиктовать.
_PASSWORD_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
TEMPORARY_PASSWORD_LENGTH = 12


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def is_valid_email(email: str) -> bool:
    normalized = normalize_email(email)
    return (
        3 <= len(normalized) <= 254
        and normalized.count("@") == 1
        and not normalized.startswith("@")
        and not normalized.endswith("@")
        and "." in normalized.split("@", 1)[1]
    )


async def find_account(
    session: AsyncSession, email: str
) -> TeacherAccountORM | None:
    """Найти учётную запись по email (регистр не важен)."""
    normalized = normalize_email(email)
    if not is_valid_email(normalized):
        return None
    return await session.scalar(
        select(TeacherAccountORM).where(TeacherAccountORM.email == normalized)
    )


async def authenticate_account(
    session: AsyncSession, email: str, password: str
) -> TeacherAccountORM | None:
    """Проверить пароль активной учётной записи. Иначе None."""
    account = await find_account(session, email)
    if account is None or not account.active:
        return None
    if not verify_password(password, account.password_hash):
        return None
    return account


def generate_temporary_password() -> str:
    return "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(TEMPORARY_PASSWORD_LENGTH))


def build_account(
    *,
    email: str,
    display_name: str,
    panel_role: str,
    yandex_enabled: bool,
    password: str,
    created_at: datetime,
) -> TeacherAccountORM:
    """Собрать модель учётной записи (хэш считается здесь, пароль не сохраняется)."""
    return TeacherAccountORM(
        id=str(uuid4()),
        email=normalize_email(email),
        display_name=display_name.strip(),
        password_hash=hash_password(password),
        panel_role=panel_role,
        yandex_enabled=yandex_enabled,
        active=True,
        created_at=created_at,
    )
