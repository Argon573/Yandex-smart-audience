"""Админка: учётные записи в БД, вход в панель и привязка Алисы через OAuth."""

import asyncio
import re
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.classroom_core.catalog import DEFAULT_CLASSROOM_ID
from app.config import settings
from app.storage.db import SessionLocal
from app.storage.models import TeacherAccountORM


def _admin_headers(client: TestClient) -> dict[str, str]:
    """Токен bootstrap-администратора: роль admin задаётся настройками сервера."""
    settings.APP_DEMO_ROLE = "admin"
    login = client.post(
        "/api/v1/auth/login",
        json={"email": settings.APP_DEMO_EMAIL, "password": settings.APP_DEMO_PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _stored_account(email: str) -> TeacherAccountORM | None:
    async def fetch() -> TeacherAccountORM | None:
        async with SessionLocal() as session:
            return await session.scalar(
                select(TeacherAccountORM).where(TeacherAccountORM.email == email)
            )

    return asyncio.run(fetch())


def _create_user(
    client: TestClient,
    headers: dict[str, str],
    email: str,
    *,
    panel_role: str = "teacher",
    yandex_enabled: bool = False,
    display_name: str = "",
):
    response = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "email": email,
            "display_name": display_name,
            "panel_role": panel_role,
            "yandex_enabled": yandex_enabled,
            "classroom_ids": [DEFAULT_CLASSROOM_ID],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _begin_oauth(client: TestClient, state: str) -> str:
    page = client.get(
        "/oauth/authorize",
        params={
            "response_type": "code",
            "client_id": "test-yandex-client",
            "redirect_uri": "http://localhost/callback",
            "state": state,
            "scope": "classroom:control",
        },
    )
    assert page.status_code == 200, page.text
    match = re.search(r'name="flow_token" value="([^"]+)"', page.text)
    assert match, page.text
    return match.group(1)


def _submit_oauth(
    client: TestClient, flow_token: str, email: str, password: str, state: str
) -> str:
    response = client.post(
        "/oauth/authorize",
        data={
            "email": email,
            "password": password,
            "client_id": "test-yandex-client",
            "redirect_uri": "http://localhost/callback",
            "state": state,
            "scope": "classroom:control",
            "consent": "true",
            "flow_token": flow_token,
        },
        follow_redirects=False,
    )
    assert response.status_code == 302, response.text
    return response.headers["location"]


def test_admin_api_is_available_only_to_admin(client: TestClient) -> None:
    anonymous = client.get("/api/v1/admin/users", headers={"Authorization": ""})
    assert anonymous.status_code == 401
    assert anonymous.json()["error"]["code"] == "unauthorized"

    # токен оператора из фикстуры — роль не admin
    denied = client.get("/api/v1/admin/users")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"

    headers = _admin_headers(client)
    allowed = client.get("/api/v1/admin/users", headers=headers)
    assert allowed.status_code == 200
    assert allowed.json() == {"items": [], "total": 0, "limit": 50, "offset": 0}


def test_admin_creates_account_with_hashed_password(client: TestClient) -> None:
    headers = _admin_headers(client)
    created = _create_user(
        client,
        headers,
        " Teacher@Example.TEST ",
        display_name="Иванова М.С.",
    )
    assert created["email"] == "teacher@example.test"
    temporary_password = created["temporary_password"]
    assert len(temporary_password) >= 8

    stored = _stored_account("teacher@example.test")
    assert stored is not None
    assert stored.password_hash.startswith("scrypt$")
    assert temporary_password not in stored.password_hash
    assert stored.active is True
    assert stored.yandex_enabled is False

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "teacher@example.test", "password": temporary_password},
    )
    assert login.status_code == 200, login.text
    payload = login.json()
    assert payload["user"]["role"] == "teacher"
    assert payload["user"]["display_name"] == "Иванова М.С."

    wrong = client.post(
        "/api/v1/auth/login",
        json={"email": "teacher@example.test", "password": "wrong-password"},
    )
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "unauthorized"


def test_admin_rejects_duplicate_and_bootstrap_email(client: TestClient) -> None:
    headers = _admin_headers(client)
    _create_user(client, headers, "teacher@example.test")

    duplicate = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={"email": "TEACHER@example.test", "panel_role": "teacher"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "already_exists"

    bootstrap = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={"email": settings.APP_DEMO_EMAIL, "panel_role": "admin"},
    )
    assert bootstrap.status_code == 400 or bootstrap.status_code == 422
    assert bootstrap.json()["error"]["code"] in {"invalid_value", "already_exists"}


def test_oauth_link_requires_yandex_flag(client: TestClient) -> None:
    headers = _admin_headers(client)
    created = _create_user(client, headers, "linked@example.test")
    temporary_password = created["temporary_password"]

    denied = _submit_oauth(
        client,
        _begin_oauth(client, "state-no-flag"),
        "linked@example.test",
        temporary_password,
        "state-no-flag",
    )
    assert "error=access_denied" in denied

    updated = client.patch(
        f"/api/v1/admin/users/{created['id']}",
        headers=headers,
        json={"yandex_enabled": True},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["yandex_enabled"] is True

    allowed_location = _submit_oauth(
        client,
        _begin_oauth(client, "state-flag"),
        "linked@example.test",
        temporary_password,
        "state-flag",
    )
    query = parse_qs(urlsplit(allowed_location).query)
    assert "code" in query and "error" not in query

    token_response = client.post(
        "/oauth/token",
        json={
            "grant_type": "authorization_code",
            "code": query["code"][0],
            "redirect_uri": "http://localhost/callback",
            "client_id": "test-yandex-client",
            "client_secret": "test-yandex-secret",
        },
    )
    assert token_response.status_code == 200
    assert token_response.json()["scope"] == "classroom:control"


def test_admin_password_reset_rotates_credentials(client: TestClient) -> None:
    headers = _admin_headers(client)
    created = _create_user(client, headers, "reset@example.test")
    temporary_password = created["temporary_password"]

    reset = client.post(
        f"/api/v1/admin/users/{created['id']}/password", headers=headers
    )
    assert reset.status_code == 200, reset.text
    new_password = reset.json()["temporary_password"]
    assert new_password != temporary_password

    old = client.post(
        "/api/v1/auth/login",
        json={"email": "reset@example.test", "password": temporary_password},
    )
    assert old.status_code == 401

    fresh = client.post(
        "/api/v1/auth/login",
        json={"email": "reset@example.test", "password": new_password},
    )
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["user"]["role"] == "teacher"


def test_admin_deactivation_revokes_panel_sessions(client: TestClient) -> None:
    headers = _admin_headers(client)
    created = _create_user(client, headers, "disabled@example.test")
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "disabled@example.test",
            "password": created["temporary_password"],
        },
    )
    assert login.status_code == 200, login.text
    teacher_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=teacher_headers).status_code == 200

    updated = client.patch(
        f"/api/v1/admin/users/{created['id']}",
        headers=headers,
        json={"active": False},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["active"] is False

    # активный токен перестаёт действовать сразу после отключения
    assert client.get("/api/v1/auth/me", headers=teacher_headers).status_code == 401

    blocked = client.post(
        "/api/v1/auth/login",
        json={
            "email": "disabled@example.test",
            "password": created["temporary_password"],
        },
    )
    assert blocked.status_code == 401


def test_admin_delete_revokes_sessions_and_removes_row(client: TestClient) -> None:
    headers = _admin_headers(client)
    created = _create_user(client, headers, "removed@example.test")
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "removed@example.test", "password": created["temporary_password"]},
    )
    assert login.status_code == 200, login.text
    teacher_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    deleted = client.delete(
        f"/api/v1/admin/users/{created['id']}", headers=headers
    )
    assert deleted.status_code == 204
    assert _stored_account("removed@example.test") is None
    assert client.get("/api/v1/auth/me", headers=teacher_headers).status_code == 401

    missing = client.delete(f"/api/v1/admin/users/{created['id']}", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_panel_role_change_applies_to_existing_session(client: TestClient) -> None:
    headers = _admin_headers(client)
    created = _create_user(client, headers, "promoted@example.test")
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "promoted@example.test",
            "password": created["temporary_password"],
        },
    )
    assert login.status_code == 200, login.text
    teacher_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # роль читается из БД на каждом запросе — без повторного входа
    assert (
        client.get("/api/v1/operator/summary", headers=teacher_headers).status_code
        == 403
    )
    updated = client.patch(
        f"/api/v1/admin/users/{created['id']}",
        headers=headers,
        json={"panel_role": "operator"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["panel_role"] == "operator"
    assert (
        client.get("/api/v1/operator/summary", headers=teacher_headers).status_code
        == 200
    )

    me = client.get("/api/v1/auth/me", headers=teacher_headers).json()
    assert me["role"] == "operator"


def test_admin_page_is_served(client: TestClient) -> None:
    response = client.get("/admin")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "/api/v1/auth/login" in response.text
    assert "/api/v1/admin/users" in response.text
    assert "/api/v1/admin/classrooms" in response.text
    assert 'id="classroom-create-form"' in response.text
