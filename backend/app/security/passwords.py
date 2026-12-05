"""Хэширование паролей учётных записей: hashlib.scrypt, без внешних зависимостей.

Формат хэша: ``scrypt$N$r$p$salt$hash`` (urlsafe-base64 без паддинга).
Пароль сохраняется в БД только в виде хэша; сверка — constant-time.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SALT_BYTES = 16
KEY_BYTES = 32
MAX_PASSWORD_LENGTH = 1024

# Границы параметров из хэша: защита от DoS при подмене строки в БД.
_MIN_N, _MAX_N = 2**10, 2**16
_MIN_R, _MAX_R = 1, 16
_MIN_P, _MAX_P = 1, 4


def hash_password(password: str) -> str:
    """Сгенерировать новый salt и вернуть стойкий хэш пароля."""
    if not 0 < len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError("password length must be 1..1024 characters")
    salt = secrets.token_bytes(SALT_BYTES)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=KEY_BYTES,
    )
    return "$".join(
        (
            "scrypt",
            str(SCRYPT_N),
            str(SCRYPT_R),
            str(SCRYPT_P),
            _b64encode(salt),
            _b64encode(derived),
        )
    )


def verify_password(password: str, encoded: str) -> bool:
    """Проверить пароль против хэша. False при неверном пароле или битом хэше."""
    if not password or len(password) > MAX_PASSWORD_LENGTH:
        return False
    parsed = _parse(encoded)
    if parsed is None:
        return False
    n, r, p, salt, expected = parsed
    try:
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
    except ValueError:
        return False
    return hmac.compare_digest(derived, expected)


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _parse(encoded: str) -> tuple[int, int, int, bytes, bytes] | None:
    try:
        algorithm, n_raw, r_raw, p_raw, salt_raw, hash_raw = encoded.split("$")
        if algorithm != "scrypt":
            return None
        n, r, p = int(n_raw), int(r_raw), int(p_raw)
        if not (_MIN_N <= n <= _MAX_N and n & (n - 1) == 0):
            return None
        if not (_MIN_R <= r <= _MAX_R and _MIN_P <= p <= _MAX_P):
            return None
        salt, expected = _b64decode(salt_raw), _b64decode(hash_raw)
    except (ValueError, TypeError):
        return None
    if not salt or not expected:
        return None
    return n, r, p, salt, expected
