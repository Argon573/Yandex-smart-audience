"""Persistent audit API, attribution, business outcomes and credential redaction.

All database access uses conftest's temporary SQLite database. Reading persisted
rows directly also avoids adding audit.viewed events to assertions about counts.
"""

import asyncio
import json
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.classroom_core.catalog import DEFAULT_CLASSROOM_ID
from app.config import settings
from app.deps import engine, in_memory_adapter, run_repository
from app.mode_engine.engine import ClassroomEngine
from app.mode_engine.models import Counters, Run, RunStep
from app.observability import audit as audit_module
from app.observability.audit import safe_details
from app.security.rate_limit import reset_rate_limits
from app.storage.db import SessionLocal
from app.storage.models import AuditEventORM, TeacherAccountORM
from tests.conftest import wait_for_run

AUDIT_URL = "/api/v1/admin/audit"
# Keep fixtures inside retention even if startup cleanup overlaps their insertion.
FILTER_START = (datetime.now(timezone.utc) - timedelta(days=2)).replace(
    hour=10, minute=0, second=0, microsecond=0,
)
FILTER_RANGE = {
    "since": FILTER_START.isoformat(),
    "until": (FILTER_START + timedelta(days=1)).isoformat(),
}


def _stored_events(**filters: Any) -> list[dict[str, Any]]:
    async def fetch() -> list[dict[str, Any]]:
        async with SessionLocal() as session:
            query = select(AuditEventORM).order_by(AuditEventORM.id)
            for name, value in filters.items():
                query = query.where(getattr(AuditEventORM, name) == value)
            rows = (await session.scalars(query)).all()
            return [
                {column.name: getattr(row, column.name) for column in AuditEventORM.__table__.columns}
                for row in rows
            ]

    return asyncio.run(fetch())


def _event(request_id: str, **filters: Any) -> dict[str, Any]:
    rows = _stored_events(request_id=request_id, **filters)
    assert len(rows) == 1, rows
    return rows[0]


def _assert_no_secrets(events: list[dict[str, Any]], *secrets: str) -> None:
    serialized = json.dumps(events, ensure_ascii=False, default=str)
    for secret in secrets:
        assert secret and secret not in serialized, "A credential or raw request value leaked into audit"


def _login(client: TestClient, email: str, password: str, **headers: str) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}, headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def admin_headers(client: TestClient) -> dict[str, str]:
    # Changing settings alone does not promote the fixture's existing operator token.
    settings.APP_DEMO_ROLE = "admin"
    tokens = _login(client, settings.APP_DEMO_EMAIL, settings.APP_DEMO_PASSWORD)
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _create_user(
    client: TestClient, headers: dict[str, str], email: str, **fields: Any
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/admin/users", headers=headers,
        json={"email": email, "panel_role": "teacher", "classroom_ids": [DEFAULT_CLASSROOM_ID], **fields},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _audit(client: TestClient, headers: dict[str, str], **params: Any) -> dict[str, Any]:
    response = client.get(AUDIT_URL, headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def filter_events(client: TestClient) -> list[dict[str, Any]]:
    """A fixed historical window excludes login/read events created by these tests."""
    specifications = [
        (0, "alice@example.test", "device.command", "D05", "success"),
        (1, "alice@example.test", "device.command", "D05", "failure"),
        (1, "bob@example.test", "device.command", "D05", "success"),
        (2, "alice@example.test", "device.command", "D06", "success"),
        (3, "alice@example.test", "mode.preview", "arrival", "success"),
        (4, "opaque-user-id", "device.command", "D05", "failure"),
    ]

    async def seed() -> list[dict[str, Any]]:
        async with SessionLocal() as session:
            rows = [
                AuditEventORM(
                    occurred_at=FILTER_START + timedelta(minutes=minute),
                    actor_type="panel", actor_id=actor, actor_name="Shared display name",
                    actor_role="operator", action=action,
                    target_type="mode" if action == "mode.preview" else "device",
                    target_id=target, outcome=outcome, http_method="POST",
                    path="/api/v1/classrooms/{classroomId}/devices/{deviceId}/commands",
                    status_code=200 if outcome == "success" else 502,
                    request_id=f"seed-{index}", client_ip="127.0.0.1", duration_ms=3,
                    details={"fixture": True},
                )
                for index, (minute, actor, action, target, outcome) in enumerate(specifications)
            ]
            session.add_all(rows)
            await session.commit()
            return [
                {column.name: getattr(row, column.name) for column in AuditEventORM.__table__.columns}
                for row in rows
            ]

    return asyncio.run(seed())


@pytest.mark.parametrize("role,status", [("anonymous", 401), ("teacher", 403), ("operator", 403)])
def test_audit_read_requires_admin_and_denial_is_recorded(
    client: TestClient, role: str, status: int
) -> None:
    headers = {"Authorization": "", "X-Request-Id": f"audit-denied-{role}"}
    if role == "operator":
        headers["Authorization"] = client.headers["Authorization"]
    elif role == "teacher":
        settings.APP_DEMO_ROLE = "teacher"
        tokens = _login(client, settings.APP_DEMO_EMAIL, settings.APP_DEMO_PASSWORD)
        headers["Authorization"] = f"Bearer {tokens['access_token']}"
    response = client.get(AUDIT_URL, headers=headers)
    assert response.status_code == status, response.text
    assert "items" not in response.json()
    event = _event(headers["X-Request-Id"])
    assert event["action"] == "audit.viewed"
    assert event["outcome"] == "failure"
    assert event["status_code"] == status
    assert event["actor_type"] == ("anonymous" if role == "anonymous" else "panel")
    assert event["actor_role"] == ("" if role == "anonymous" else role)


def test_audit_read_returns_persisted_schema_and_records_one_view(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    before = _stored_events()
    request_id = "audit-successful-view"
    page = _audit(client, {**admin_headers, "X-Request-Id": request_id})
    assert page["total"] == len(before)
    assert (page["limit"], page["offset"]) == (50, 0)
    assert {item["id"] for item in page["items"]} == {item["id"] for item in before}
    required = {
        "id", "occurred_at", "actor_type", "actor_id", "actor_name", "actor_role",
        "action", "target_type", "target_id", "outcome", "http_method", "path",
        "status_code", "request_id", "client_ip", "duration_ms", "details",
    }
    for item in page["items"]:
        assert required <= item.keys()
        assert datetime.fromisoformat(item["occurred_at"].replace("Z", "+00:00")).utcoffset() == timedelta(0)
        assert isinstance(item["details"], dict)
        assert item["duration_ms"] >= 0
    viewed = _event(request_id)
    assert viewed["action"] == "audit.viewed"
    assert viewed["actor_id"] == settings.APP_DEMO_EMAIL
    assert viewed["actor_role"] == "admin"
    assert viewed["outcome"] == "success"
    assert viewed["status_code"] == 200
    assert len(_stored_events()) == len(before) + 1


@pytest.mark.parametrize(
    "filters,indexes",
    [
        ({"actor": "alice@example.test"}, [4, 3, 1, 0]),
        ({"actor": "opaque-user-id"}, [5]),
        ({"actor": "alice"}, []),
        ({"actor": "Shared display name"}, []),
        ({"action": "device.command"}, [5, 3, 2, 1, 0]),
        ({"action": "device"}, []),
        ({"target": "D05"}, [5, 2, 1, 0]),
        ({"target": "D0"}, []),
        ({"outcome": "failure"}, [5, 1]),
        ({"outcome": "success"}, [4, 3, 2, 0]),
        ({"actor": "alice@example.test", "action": "device.command", "target": "D05", "outcome": "failure"}, [1]),
    ],
)
def test_audit_filters_are_exact_and_combine(
    client: TestClient, admin_headers: dict[str, str],
    filter_events: list[dict[str, Any]], filters: dict[str, str], indexes: list[int],
) -> None:
    page = _audit(client, admin_headers, **FILTER_RANGE, **filters)
    assert page["total"] == len(indexes)
    assert [item["id"] for item in page["items"]] == [filter_events[index]["id"] for index in indexes]


def test_audit_pagination_is_newest_first_with_id_tiebreaker(
    client: TestClient, admin_headers: dict[str, str], filter_events: list[dict[str, Any]]
) -> None:
    expected = sorted(filter_events, key=lambda event: (event["occurred_at"], event["id"]), reverse=True)
    received = []
    for offset in (0, 2, 4):
        page = _audit(client, admin_headers, **FILTER_RANGE, limit=2, offset=offset)
        assert (page["total"], page["limit"], page["offset"]) == (6, 2, offset)
        received.extend(item["id"] for item in page["items"])
    assert received == [item["id"] for item in expected]
    beyond = _audit(client, admin_headers, **FILTER_RANGE, limit=1, offset=99)
    assert beyond == {"items": [], "total": 6, "limit": 1, "offset": 99}
    assert len(_audit(client, admin_headers, **FILTER_RANGE, limit=200)["items"]) == 6


@pytest.mark.parametrize(
    "since,until",
    [
        tuple((FILTER_START + timedelta(minutes=1)).isoformat().replace("+00:00", "Z") for _ in range(2)),
        tuple((FILTER_START + timedelta(minutes=1)).astimezone(timezone(timedelta(hours=offset))).isoformat()
              for offset in (3, -4)),
        tuple((FILTER_START + timedelta(minutes=1)).replace(tzinfo=None).isoformat() for _ in range(2)),
    ],
)
def test_audit_time_range_is_inclusive_and_naive_dates_mean_utc(
    client: TestClient, admin_headers: dict[str, str], filter_events: list[dict[str, Any]],
    since: str, until: str,
) -> None:
    page = _audit(client, admin_headers, since=since, until=until)
    assert page["total"] == 2
    assert [item["id"] for item in page["items"]] == [filter_events[2]["id"], filter_events[1]["id"]]
    for item in page["items"]:
        assert datetime.fromisoformat(item["occurred_at"].replace("Z", "+00:00")) == FILTER_START + timedelta(minutes=1)
        assert item["occurred_at"].endswith(("+00:00", "Z"))


@pytest.mark.parametrize(
    "params,code,status",
    [
        ({"limit": 0}, "validation_error", 400),
        ({"limit": 201}, "validation_error", 400),
        ({"limit": "many"}, "validation_error", 400),
        ({"offset": -1}, "validation_error", 400),
        ({"outcome": "pending"}, "validation_error", 400),
        ({"since": "not-a-date"}, "validation_error", 400),
        ({"until": "2024-99-99"}, "validation_error", 400),
        ({"actor": "a" * 255}, "validation_error", 400),
        ({"action": "a" * 97}, "validation_error", 400),
        ({"target": "a" * 255}, "validation_error", 400),
        ({"since": "2024-04-11T00:00:00Z", "until": "2024-04-10T00:00:00Z"}, "invalid_value", 422),
    ],
)
def test_invalid_audit_filters_are_rejected_and_audited(
    client: TestClient, admin_headers: dict[str, str], params: dict[str, Any], code: str, status: int
) -> None:
    response = client.get(
        AUDIT_URL, headers={**admin_headers, "X-Request-Id": "audit-invalid-filter"}, params=params
    )
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    event = _event("audit-invalid-filter")
    assert event["action"] == "audit.viewed"
    assert event["outcome"] == "failure"
    assert event["details"]["error_code"] == code


def test_user_crud_snapshots_and_actor_survive_both_accounts_being_deleted(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    administrator = _create_user(
        client, admin_headers, "auditor@example.test", panel_role="admin", display_name="Audit Administrator"
    )
    tokens = _login(client, administrator["email"], administrator["temporary_password"])
    actor_headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    created = _create_user(
        client, {**actor_headers, "X-Request-Id": "user-create"},
        "snapshot@example.test", display_name="Original Name",
    )
    target = created["id"]
    updated = client.patch(
        f"/api/v1/admin/users/{target}", headers={**actor_headers, "X-Request-Id": "user-update"},
        json={"display_name": "Changed Name", "panel_role": "operator", "yandex_enabled": True},
    )
    assert updated.status_code == 200, updated.text
    reset = client.post(
        f"/api/v1/admin/users/{target}/password",
        headers={**actor_headers, "X-Request-Id": "user-password"},
    )
    assert reset.status_code == 200, reset.text
    assert client.delete(
        f"/api/v1/admin/users/{target}", headers={**actor_headers, "X-Request-Id": "user-delete"}
    ).status_code == 204
    assert client.delete(
        f"/api/v1/admin/users/{administrator['id']}", headers=admin_headers
    ).status_code == 204

    async def remaining_accounts() -> list[str]:
        async with SessionLocal() as session:
            return list((await session.scalars(select(TeacherAccountORM.id))).all())

    assert asyncio.run(remaining_accounts()) == []
    rows = _stored_events(target_id=target)
    assert [row["action"] for row in rows] == [
        "user.created", "user.updated", "user.password_reset", "user.deleted",
    ]
    for row, status in zip(rows, (201, 200, 200, 204)):
        assert row["actor_type"] == "panel"
        assert row["actor_id"] == administrator["email"]
        assert row["actor_name"] == "Audit Administrator"
        assert row["actor_role"] == "admin"
        assert row["target_type"] == "user"
        assert row["outcome"] == "success"
        assert row["status_code"] == status
        assert target not in row["path"]
    assert rows[0]["details"]["after"]["id"] == target
    assert rows[0]["details"]["after"]["display_name"] == "Original Name"
    assert rows[1]["details"]["before"]["display_name"] == "Original Name"
    assert rows[1]["details"]["after"]["display_name"] == "Changed Name"
    assert rows[1]["details"]["after"]["panel_role"] == "operator"
    assert set(rows[1]["details"]["changed_fields"]) == {"display_name", "panel_role", "yandex_enabled"}
    assert rows[2]["details"]["sessions_revoked"] is True
    assert rows[3]["details"]["before"]["display_name"] == "Changed Name"
    assert rows[3]["details"]["before"]["email"] == created["email"]
    assert rows[3]["details"]["sessions_revoked"] is True
    page = _audit(client, admin_headers, target=target)
    assert {item["id"] for item in page["items"]} == {row["id"] for row in rows}
    _assert_no_secrets(
        _stored_events(), administrator["temporary_password"], created["temporary_password"],
        reset.json()["temporary_password"], tokens["access_token"], tokens["refresh_token"],
    )


def test_login_success_and_anonymous_failure_have_distinct_attribution(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    account = _create_user(client, admin_headers, "identity@example.test", display_name="Known Teacher")
    tokens = _login(
        client, " Identity@Example.TEST ", account["temporary_password"], **{"X-Request-Id": "login-good"}
    )
    bad_password = "audit-wrong-password-must-not-be-recorded"
    failed = client.post(
        "/api/v1/auth/login", headers={"X-Request-Id": "login-bad"},
        json={"email": " Identity@Example.TEST ", "password": bad_password},
    )
    assert failed.status_code == 401
    success, failure = _event("login-good"), _event("login-bad")
    assert success["action"] == failure["action"] == "auth.login"
    assert success["actor_id"] == account["email"]
    assert success["actor_name"] == "Known Teacher"
    assert success["actor_role"] == "teacher"
    assert success["outcome"] == "success"
    assert failure["actor_type"] == "anonymous"
    assert failure["actor_id"] == failure["actor_name"] == failure["actor_role"] == ""
    assert failure["details"]["attempted_email"] == account["email"]
    assert failure["outcome"] == "failure"
    assert failure["details"]["error_code"] == "unauthorized"
    _assert_no_secrets(
        _stored_events(), account["temporary_password"], bad_password,
        tokens["access_token"], tokens["refresh_token"],
    )


def test_refresh_rotation_replay_and_family_revocation_are_persisted(client: TestClient) -> None:
    original = _login(client, settings.APP_DEMO_EMAIL, settings.APP_DEMO_PASSWORD)
    rotated = client.post(
        "/api/v1/auth/refresh", headers={"X-Request-Id": "refresh-good"},
        json={"refresh_token": original["refresh_token"]},
    )
    assert rotated.status_code == 200, rotated.text
    fresh = rotated.json()
    assert fresh["refresh_token"] != original["refresh_token"]
    replay = client.post(
        "/api/v1/auth/refresh", headers={"X-Request-Id": "refresh-replay"},
        json={"refresh_token": original["refresh_token"]},
    )
    assert replay.status_code == 401
    for tokens in (original, fresh):
        assert client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
        ).status_code == 401
    assert client.post(
        "/api/v1/auth/refresh", json={"refresh_token": fresh["refresh_token"]}
    ).status_code == 401
    success, failure = _event("refresh-good"), _event("refresh-replay")
    assert success["action"] == failure["action"] == "auth.refresh"
    assert success["outcome"] == "success"
    assert failure["outcome"] == "failure"
    assert failure["status_code"] == 401
    assert failure["actor_type"] == "anonymous"
    assert failure["actor_id"] == failure["actor_name"] == failure["actor_role"] == ""
    assert failure["target_id"] == settings.APP_DEMO_EMAIL
    assert failure["details"]["reason"] == "refresh_replayed"
    assert failure["details"]["sessions_revoked"] is True
    _assert_no_secrets(
        _stored_events(), original["access_token"], original["refresh_token"],
        fresh["access_token"], fresh["refresh_token"],
    )


def test_logout_records_actor_and_revokes_the_session(client: TestClient) -> None:
    response = client.post("/api/v1/auth/logout", headers={"X-Request-Id": "audit-logout"})
    assert response.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401
    event = _event("audit-logout")
    assert event["action"] == "auth.logout"
    assert event["actor_id"] == event["target_id"] == settings.APP_DEMO_EMAIL
    assert event["actor_role"] == "operator"
    assert event["outcome"] == "success"
    assert event["status_code"] == 204
    assert event["details"]["sessions_revoked"] is True


def test_denied_and_invalid_mutations_are_audited_without_creating_a_user(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    denied = client.post(
        "/api/v1/admin/users", headers={"X-Request-Id": "denied-user-create"},
        json={"email": "denied@example.test", "panel_role": "teacher"},
    )
    assert denied.status_code == 403
    invalid = client.post(
        "/api/v1/admin/users", headers={**admin_headers, "X-Request-Id": "invalid-user-create"},
        json={"email": "invalid@example.test", "panel_role": "superuser", "raw_body": "private-body-marker"},
    )
    assert invalid.status_code == 400
    denied_event, invalid_event = _event("denied-user-create"), _event("invalid-user-create")
    for event, status, code in ((denied_event, 403, "forbidden"), (invalid_event, 400, "validation_error")):
        assert event["action"] == "user.created"
        assert event["outcome"] == "failure"
        assert event["status_code"] == status
        assert event["details"]["error_code"] == code
    assert denied_event["actor_role"] == "operator"
    assert invalid_event["actor_role"] == "admin"
    assert client.get("/api/v1/admin/users", headers=admin_headers).json()["total"] == 0
    _assert_no_secrets(_stored_events(), "private-body-marker")


def test_login_rate_limit_denial_is_persisted_without_credentials(client: TestClient) -> None:
    reset_rate_limits()
    password = "rate-limit-private-password"
    for index in range(6):
        response = client.post(
            "/api/v1/auth/login", headers={"X-Request-Id": f"limited-login-{index}"},
            json={"email": "missing@example.test", "password": password},
        )
        assert response.status_code == (401 if index < 5 else 429), response.text
        event = _event(f"limited-login-{index}")
        assert event["action"] == "auth.login"
        assert event["outcome"] == "failure"
        assert event["status_code"] == response.status_code
        assert event["actor_type"] == "anonymous"
    assert int(response.headers["retry-after"]) > 0
    assert _event("limited-login-5")["details"]["error_code"] == "rate_limited"
    _assert_no_secrets(_stored_events(), password)


def test_request_metadata_uses_route_template_and_ignores_query_and_private_headers(client: TestClient) -> None:
    bearer = client.headers["Authorization"].split(" ", 1)[1]
    response = client.get(
        f"/api/v1/classrooms/{DEFAULT_CLASSROOM_ID}/devices/D05",
        params={"code": "private-query-code", "token": "private-query-token", "raw": "private-query-raw"},
        headers={
            "X-Request-Id": "audit-safe-metadata", "X-Forwarded-For": "203.0.113.99",
            "X-Private": "private-header-marker", "Cookie": "session=private-cookie-marker",
        },
    )
    assert response.status_code == 200, response.text
    event = _event("audit-safe-metadata")
    assert event["path"] == "/api/v1/classrooms/{classroomId}/devices/{deviceId}"
    assert DEFAULT_CLASSROOM_ID not in event["path"]
    assert event["http_method"] == "GET"
    assert event["client_ip"] == "testclient"
    assert event["duration_ms"] >= 0
    _assert_no_secrets(
        _stored_events(), bearer, "private-query-code", "private-query-token", "private-query-raw",
        "private-header-marker", "private-cookie-marker", "203.0.113.99",
    )


def test_safe_details_removes_nested_secret_keys_and_preserves_safe_facts() -> None:
    unsafe_keys = [
        "password", "PASSWORD_HASH", "passwd", "client_secret", "access_token", "refresh_token",
        "flow_token", "Authorization", "Cookie", "credentials", "code", "flow", "oauth_state", "redirect_uri",
    ]
    unsafe = {key: f"private-{index}" for index, key in enumerate(unsafe_keys)}
    value = {"before": unsafe, "items": [{"after": unsafe, "enabled": True}], "error_code": "invalid_grant", **unsafe}
    result = safe_details(value)
    assert result == {"before": {}, "items": [{"after": {}, "enabled": True}], "error_code": "invalid_grant"}
    assert set(unsafe_keys) <= value.keys(), "Redaction must not mutate the caller's input"


def test_safe_details_bounds_untrusted_sizes_and_non_json_values() -> None:
    result = safe_details({"long": "x" * 5000, "items": list(range(150)), "nan": math.nan, "infinity": math.inf, "other": object()})
    assert len(result["long"]) <= 2048
    assert result["items"][:100] == list(range(100))
    assert len(result["items"]) <= 101
    assert result["nan"] is result["infinity"] is None
    json.dumps(result, allow_nan=False)


def test_safe_details_bounds_the_entire_tree_without_mutating_input() -> None:
    value = {"items": [{"state": "x" * 2048, "sequence": index} for index in range(100)]}
    result = safe_details(value)
    serialized = json.dumps(result, allow_nan=False)
    assert len(serialized) < 20_000
    assert "truncated" in serialized
    assert result["items"][0] == value["items"][0]
    assert len(value["items"]) == 100
    assert all(item["state"] == "x" * 2048 for item in value["items"])


def _oauth_flow(client: TestClient, state: str) -> str:
    response = client.get(
        "/oauth/authorize", headers={"Authorization": ""},
        params={"response_type": "code", "client_id": settings.YANDEX_CLIENT_ID,
                "redirect_uri": "http://localhost/callback", "state": state, "scope": "classroom:control"},
    )
    assert response.status_code == 200, response.text
    match = re.search(r'name="flow_token" value="([^"]+)"', response.text)
    assert match, response.text
    return match.group(1)


def test_oauth_redirect_failures_and_token_exchange_do_not_log_secrets(client: TestClient) -> None:
    bad_password = "private-oauth-wrong-password"
    collected_secrets = [settings.YANDEX_DEMO_PASSWORD, settings.YANDEX_CLIENT_SECRET, bad_password]
    for allowed in (False, True):
        state = f"private-oauth-state-{allowed}"
        flow = _oauth_flow(client, state)
        collected_secrets.extend((state, flow))
        response = client.post(
            "/oauth/authorize", headers={"Authorization": "", "X-Request-Id": f"oauth-submit-{allowed}"},
            data={
                "email": settings.YANDEX_DEMO_EMAIL,
                "password": settings.YANDEX_DEMO_PASSWORD if allowed else bad_password,
                "client_id": settings.YANDEX_CLIENT_ID, "redirect_uri": "http://localhost/callback",
                "state": state, "scope": "classroom:control", "consent": "true", "flow_token": flow,
            }, follow_redirects=False,
        )
        assert response.status_code == 302, response.text
        event = _event(f"oauth-submit-{allowed}")
        assert event["action"] == "oauth.authorize"
        assert event["outcome"] == ("success" if allowed else "failure")
        assert event["status_code"] == 302
        query = parse_qs(urlsplit(response.headers["location"]).query)
        if not allowed:
            assert query["error"] == ["access_denied"]
            assert event["actor_type"] == "anonymous"
            assert event["details"]["attempted_email"] == settings.YANDEX_DEMO_EMAIL
            continue
        assert event["actor_type"] == "yandex"
        assert event["actor_id"] == settings.YANDEX_DEMO_EMAIL
        code = query["code"][0]
        collected_secrets.append(code)
        body = {"grant_type": "authorization_code", "code": code, "redirect_uri": "http://localhost/callback",
                "client_id": settings.YANDEX_CLIENT_ID, "client_secret": settings.YANDEX_CLIENT_SECRET}
        exchanged = client.post("/oauth/token", headers={"X-Request-Id": "oauth-exchanged"}, json=body)
        assert exchanged.status_code == 200, exchanged.text
        collected_secrets.extend((exchanged.json()["access_token"], exchanged.json()["refresh_token"]))
        assert _event("oauth-exchanged")["outcome"] == "success"
        replay = client.post("/oauth/token", headers={"X-Request-Id": "oauth-code-replayed"}, json=body)
        assert replay.status_code == 400
        assert _event("oauth-code-replayed")["outcome"] == "failure"
        assert _event("oauth-code-replayed")["details"]["error_code"] == "invalid_grant"
    _assert_no_secrets(_stored_events(), *collected_secrets)


@pytest.mark.parametrize("consumed", [False, True])
def test_oauth_revoke_attributes_only_a_current_token(client: TestClient, consumed: bool) -> None:
    state = f"audit-revoke-{consumed}"
    flow = _oauth_flow(client, state)
    authorized = client.post(
        "/oauth/authorize", headers={"Authorization": ""},
        data={
            "email": settings.YANDEX_DEMO_EMAIL, "password": settings.YANDEX_DEMO_PASSWORD,
            "client_id": settings.YANDEX_CLIENT_ID, "redirect_uri": "http://localhost/callback",
            "state": state, "scope": "classroom:control", "consent": "true", "flow_token": flow,
        }, follow_redirects=False,
    )
    assert authorized.status_code == 302
    code = parse_qs(urlsplit(authorized.headers["location"]).query)["code"][0]
    credentials = {"client_id": settings.YANDEX_CLIENT_ID, "client_secret": settings.YANDEX_CLIENT_SECRET}
    exchanged = client.post("/oauth/token", json={
        **credentials, "grant_type": "authorization_code", "code": code,
        "redirect_uri": "http://localhost/callback",
    })
    assert exchanged.status_code == 200, exchanged.text
    original = current = exchanged.json()
    if consumed:
        rotated = client.post("/oauth/token", json={
            **credentials, "grant_type": "refresh_token", "refresh_token": original["refresh_token"],
        })
        assert rotated.status_code == 200, rotated.text
        current = rotated.json()
    revoked = client.post(
        "/oauth/revoke", headers={"X-Request-Id": "audit-revoke"},
        json={**credentials, "token": original["refresh_token"]},
    )
    assert revoked.status_code == 200, revoked.text
    event = _event("audit-revoke")
    assert event["action"] == "oauth.revoke"
    assert event["outcome"] == "success"
    assert event["target_id"] == settings.YANDEX_DEMO_EMAIL
    assert event["details"]["family_revoked"] is True
    assert event["actor_type"] == ("anonymous" if consumed else "yandex")
    assert event["actor_id"] == ("" if consumed else settings.YANDEX_DEMO_EMAIL)
    assert client.get("/v1.0/user/devices", headers={
        "Authorization": f"Bearer {current['access_token']}", "X-Request-Id": "audit-revoke-proof",
    }).status_code == 401
    _assert_no_secrets(
        _stored_events(), original["access_token"], original["refresh_token"],
        current["access_token"], current["refresh_token"],
    )


@pytest.mark.parametrize("operation", ["query", "action"])
def test_provider_business_failure_is_audited_as_failure_even_with_http_200(
    client: TestClient, provider_auth: dict[str, str], operation: str
) -> None:
    capability = {"type": "devices.capabilities.on_off", "state": {"instance": "on", "value": False}}
    devices = [{"id": "not-real", "custom_data": {"secret": "private-provider-body"}, "capabilities": [capability]}]
    body = {"devices": devices} if operation == "query" else {"payload": {"devices": devices}}
    response = client.post(
        f"/v1.0/user/devices/{operation}", json=body,
        headers={**provider_auth, "X-Request-Id": f"provider-failure-{operation}"},
    )
    assert response.status_code == 200, response.text
    result = response.json()["payload"]["devices"][0]
    if operation == "query":
        assert result["error_code"] == "DEVICE_NOT_FOUND"
    else:
        assert result["capabilities"][0]["state"]["action_result"]["status"] == "ERROR"
    event = _event(f"provider-failure-{operation}")
    assert event["actor_type"] == "yandex"
    assert event["actor_id"] == settings.YANDEX_DEMO_EMAIL
    assert event["actor_role"] == "voice"
    assert event["outcome"] == "failure"
    assert event["status_code"] == 200
    _assert_no_secrets(_stored_events(), "private-provider-body", provider_auth["Authorization"].split(" ", 1)[1])


@pytest.mark.parametrize("unavailable", [False, True])
def test_manual_command_records_target_before_after_and_failures(client: TestClient, unavailable: bool) -> None:
    if unavailable:
        fault = client.post(
            f"/api/v1/operator/classrooms/{DEFAULT_CLASSROOM_ID}/simulator/faults",
            json={"device_id": "D05", "kind": "unavailable"},
        )
        assert fault.status_code == 201, fault.text
    response = client.post(
        f"/api/v1/classrooms/{DEFAULT_CLASSROOM_ID}/devices/D05/commands", headers={"X-Request-Id": "manual-command"},
        json={"commands": [{"type": "devices.capabilities.range", "instance": "brightness", "value": 15}]},
    )
    assert response.status_code == (502 if unavailable else 200), response.text
    event = _event("manual-command")
    assert event["action"] == "device.command"
    assert event["actor_type"] == "panel"
    assert event["actor_id"] == settings.APP_DEMO_EMAIL
    assert event["actor_role"] == "operator"
    assert event["target_type"] == "device"
    assert event["target_id"] == "D05"
    assert event["path"] == "/api/v1/classrooms/{classroomId}/devices/{deviceId}/commands"
    assert event["outcome"] == ("failure" if unavailable else "success")
    assert event["details"]["target"]["brightness"] == 15
    assert event["details"]["before"]["brightness"] == 60
    if unavailable:
        assert event["details"]["error_code"] == "adapter_unreachable"
    else:
        assert event["details"]["after"]["brightness"] == 15


def test_mode_preview_uses_documented_audit_action(client: TestClient) -> None:
    response = client.post(
        f"/api/v1/classrooms/{DEFAULT_CLASSROOM_ID}/modes/arrival/preview", headers={"X-Request-Id": "preview-action-contract"}
    )
    assert response.status_code == 200, response.text
    event = _event("preview-action-contract")
    assert event["action"] == "mode.preview"
    assert event["target_type"] == "mode"
    assert event["target_id"] == "arrival"
    assert event["outcome"] == "success"


def test_background_run_uses_real_initiator_and_audit_survives_simulator_reset(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    account = _create_user(client, admin_headers, "run-owner@example.test", display_name="Actual Run Owner")
    tokens = _login(client, account["email"], account["temporary_password"])
    client.headers["Authorization"] = f"Bearer {tokens['access_token']}"
    preview_response = client.post(
        f"/api/v1/classrooms/{DEFAULT_CLASSROOM_ID}/modes/arrival/preview", headers={"X-Request-Id": "run-preview"}
    )
    assert preview_response.status_code == 200, preview_response.text
    preview = preview_response.json()
    body = {"mode_id": "arrival", "preview_hash": preview["preview_hash"], "ack_warnings": []}
    response = client.post(
        f"/api/v1/classrooms/{DEFAULT_CLASSROOM_ID}/runs", json=body,
        headers={"Idempotency-Key": "audit-run-once", "X-Request-Id": "run-initiated"},
    )
    assert response.status_code == 201, response.text
    run = wait_for_run(client, response.json()["id"])
    assert run["status"] == "applied", run
    assert run["requested_by"]["id"] == account["email"]
    assert run["requested_by"]["display_name"] == "Actual Run Owner"
    assert run["requested_by"]["role"] == "teacher"
    preview_event = _event("run-preview")
    assert preview_event["actor_id"] == account["email"]
    assert preview_event["target_id"] == "arrival"
    requested = _event("run-initiated", action="run.requested")
    assert requested["actor_id"] == account["email"]
    assert requested["target_type"] == "run"
    assert requested["target_id"] == run["id"]
    lifecycle = [event for event in _stored_events() if event["action"] in {"run.created", "run.step", "run.finished"}]
    assert sum(event["action"] == "run.created" for event in lifecycle) == 1
    assert sum(event["action"] == "run.finished" for event in lifecycle) == 1
    steps = [event for event in lifecycle if event["action"] == "run.step"]
    assert len(steps) == len(run["steps"])
    assert {event["details"]["sequence"] for event in steps} == {step["sequence"] for step in run["steps"]}
    for event in lifecycle:
        assert event["actor_id"] == account["email"]
        assert event["actor_name"] == "Actual Run Owner"
        assert event["actor_role"] == "teacher"
        assert event["request_id"] == "run-initiated"
        assert event["details"]["run_id"] == run["id"]
        assert event["outcome"] == "success"
    for event in steps:
        assert event["target_type"] == "device"
        step = next(step for step in run["steps"] if step["sequence"] == event["details"]["sequence"])
        assert event["target_id"] == step["device_id"]
        assert event["details"]["status"] == step["status"]
        assert event["details"]["target"] == step["target"]
    retry = client.post(
        f"/api/v1/classrooms/{DEFAULT_CLASSROOM_ID}/runs", json=body, headers={"Idempotency-Key": "audit-run-once"}
    )
    assert retry.status_code == 200, retry.text
    assert retry.json()["id"] == run["id"]
    assert [event["id"] for event in _stored_events() if event["action"] in {"run.created", "run.step", "run.finished"}] == [event["id"] for event in lifecycle]

    before_reset = {event["id"] for event in _stored_events()}
    reset = client.post(
        f"/api/v1/operator/classrooms/{DEFAULT_CLASSROOM_ID}/simulator/reset",
        headers={**admin_headers, "X-Request-Id": "audit-simulator-reset"},
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["restored"] is True
    assert client.get("/api/v1/runs").json()["total"] == 0
    assert before_reset <= {event["id"] for event in _stored_events()}
    assert _event("audit-simulator-reset")["outcome"] == "success"
    assert _audit(client, admin_headers, action="run.finished", target=run["id"])["total"] == 1


def test_background_internal_failure_records_system_actor_and_original_initiator(client: TestClient, monkeypatch) -> None:
    async def fail_execution(run, mode):
        raise RuntimeError("private-background-exception-marker")

    monkeypatch.setattr(engine, "_execute_steps", fail_execution)
    preview_response = client.post(f"/api/v1/classrooms/{DEFAULT_CLASSROOM_ID}/modes/arrival/preview")
    assert preview_response.status_code == 200, preview_response.text
    response = client.post(
        f"/api/v1/classrooms/{DEFAULT_CLASSROOM_ID}/runs", headers={"X-Request-Id": "failed-background-run"},
        json={"mode_id": "arrival", "preview_hash": preview_response.json()["preview_hash"], "ack_warnings": []},
    )
    assert response.status_code == 201, response.text
    run = wait_for_run(client, response.json()["id"])
    assert run["status"] == "failed"
    event = _event("failed-background-run", action="run.finished")
    assert event["actor_type"] == event["actor_id"] == event["actor_role"] == "system"
    assert event["target_id"] == run["id"]
    assert event["outcome"] == "failure"
    assert event["details"]["status"] == "failed"
    assert event["details"]["error_code"] == "internal_error"
    assert event["details"]["reason"] == "internal_error"
    assert event["details"]["initiated_by"]["id"] == settings.APP_DEMO_EMAIL
    assert event["details"]["initiated_by"]["role"] == "operator"
    assert event["details"]["initiated_by"]["actor_type"] == "panel"
    _assert_no_secrets(_stored_events(), "private-background-exception-marker")


@pytest.mark.parametrize("terminal_status", ["applied", "failed"])
def test_repository_unchanged_waves_and_terminal_updates_do_not_duplicate_events(
    client: TestClient, terminal_status: str
) -> None:
    run_id = str(uuid4())
    now = datetime.now(timezone.utc)
    run = Run(
        id=run_id, mode_id="arrival", classroom_id=DEFAULT_CLASSROOM_ID, created_at=now, started_at=now,
        requested_by={"id": "repository-owner@example.test", "display_name": "Repository Owner",
                      "role": "operator", "actor_type": "panel", "request_id": "repository-dedup"},
        steps=[
            RunStep(run_id=run_id, sequence=1, device_id="D01", target={"on": True}),
            RunStep(run_id=run_id, sequence=2, device_id="D05", target={"brightness": 15}),
        ],
    )
    asyncio.run(run_repository.save_run(run))
    assert [event["action"] for event in _stored_events(request_id="repository-dedup")] == ["run.created"]
    run.steps[0].status = "applied"
    run.steps[0].before = {"on": False}
    run.steps[0].after = {"on": True}
    run.counters = Counters(applied=1)
    asyncio.run(run_repository.update_run(run))
    first_wave_ids = [event["id"] for event in _stored_events(request_id="repository-dedup")]
    asyncio.run(run_repository.update_run(run))
    assert [event["id"] for event in _stored_events(request_id="repository-dedup")] == first_wave_ids

    run.steps[1].status = "error" if terminal_status == "failed" else "skipped"
    run.steps[1].error_code = "device_timeout" if terminal_status == "failed" else None
    run.status = terminal_status
    run.counters = Counters(applied=1, error=int(terminal_status == "failed"), skipped=int(terminal_status == "applied"))
    run.finished_at = now + timedelta(milliseconds=12)
    run.duration_ms = 12
    asyncio.run(run_repository.update_run(run))
    terminal_events = _stored_events(request_id="repository-dedup")

    async def repeat_from_new_sessions() -> None:
        for _ in range(2):
            stored = await run_repository.get_run(run_id)
            assert stored is not None
            await run_repository.update_run(stored)

    asyncio.run(repeat_from_new_sessions())
    assert _stored_events(request_id="repository-dedup") == terminal_events
    assert [event["action"] for event in terminal_events] == ["run.created", "run.step", "run.step", "run.finished"]
    assert [event["details"]["sequence"] for event in terminal_events if event["action"] == "run.step"] == [1, 2]
    assert terminal_events[-1]["details"]["status"] == terminal_status
    assert terminal_events[-1]["outcome"] == ("failure" if terminal_status == "failed" else "success")
    for event in terminal_events:
        assert event["actor_id"] == "repository-owner@example.test"
        assert event["details"]["run_id"] == run_id


def test_restart_recovery_records_system_actor_retains_initiator_and_runs_once(client: TestClient) -> None:
    run_id = str(uuid4())
    now = datetime.now(timezone.utc) - timedelta(seconds=5)
    initiator = {
        "id": "interrupted-owner@example.test", "display_name": "Interrupted Teacher",
        "role": "teacher", "actor_type": "panel", "request_id": "restart-initiator",
    }
    interrupted = Run(
        id=run_id, mode_id="arrival", classroom_id=DEFAULT_CLASSROOM_ID, requested_by=initiator,
        created_at=now, started_at=now, counters=Counters(applied=1),
        steps=[
            RunStep(run_id=run_id, sequence=1, device_id="D01", status="applied", before={"on": False},
                    target={"on": True}, after={"on": True}, finished_at=now),
            RunStep(run_id=run_id, sequence=2, device_id="D05", target={"brightness": 15}),
        ],
    )

    async def recover():
        await run_repository.save_run(interrupted)
        # A fresh engine has no tasks or cached runs, as after a process restart.
        restarted = ClassroomEngine(in_memory_adapter, run_repository)
        assert await restarted.recover_interrupted_runs() == 1
        stored = await run_repository.get_run(run_id)
        assert stored is not None
        assert await restarted.recover_interrupted_runs() == 0
        await run_repository.update_run(stored, system_reason="server_restart")
        return stored

    recovered = asyncio.run(recover())
    assert recovered.status == "failed"
    assert recovered.error_code == "run_interrupted"
    assert recovered.requested_by == initiator
    assert recovered.counters == Counters(applied=1, error=1)
    assert recovered.steps[0].status == "applied"
    assert recovered.steps[1].status == "error"
    assert recovered.steps[1].error_code == "run_interrupted"
    events = _stored_events(request_id="restart-initiator")
    assert [event["action"] for event in events] == ["run.created", "run.step", "run.step", "run.finished"]
    assert events[0]["actor_id"] == events[1]["actor_id"] == initiator["id"]
    assert events[1]["target_id"] == "D01"
    for event in events[2:]:
        assert event["actor_type"] == event["actor_id"] == event["actor_role"] == "system"
        assert event["outcome"] == "failure"
        assert event["details"]["reason"] == "server_restart"
        assert event["details"]["run_id"] == run_id
        assert event["details"]["initiated_by"] == {key: initiator[key] for key in ("id", "display_name", "role", "actor_type")}
    assert events[2]["target_id"] == "D05"
    assert events[2]["details"]["status"] == "error"
    assert events[3]["target_id"] == run_id
    assert events[3]["details"]["error_code"] == "run_interrupted"


@pytest.mark.parametrize("operation", ["create", "update"])
def test_account_mutation_rolls_back_when_atomic_audit_event_cannot_be_created(
    client: TestClient, admin_headers: dict[str, str], monkeypatch, caplog, operation: str
) -> None:
    email = "atomic-audit@example.test"
    original = None
    if operation == "update":
        original = _create_user(client, admin_headers, email, display_name="Before Failed Update")
    original_event_ids = [event["id"] for event in _stored_events()]
    original_request_event = audit_module._request_event

    def fail_mutation_event(request, status_code):
        if request.headers.get("X-Request-Id") == "audit-atomic-mutation" and request.method in {"POST", "PATCH"}:
            raise RuntimeError("audit event construction failed")
        return original_request_event(request, status_code)

    monkeypatch.setattr(audit_module, "_request_event", fail_mutation_event)
    headers = {**admin_headers, "X-Request-Id": "audit-atomic-mutation"}
    with pytest.raises(RuntimeError, match="audit event construction failed"):
        if operation == "create":
            client.post("/api/v1/admin/users", headers=headers, json={"email": email, "display_name": "Never Committed"})
        else:
            client.patch(
                f"/api/v1/admin/users/{original['id']}", headers=headers,
                json={"display_name": "Never Committed", "panel_role": "operator", "yandex_enabled": True},
            )

    async def stored_account():
        async with SessionLocal() as session:
            account = await session.scalar(select(TeacherAccountORM).where(TeacherAccountORM.email == email))
            if account is None:
                return None
            return {"id": account.id, "display_name": account.display_name,
                    "panel_role": account.panel_role, "yandex_enabled": account.yandex_enabled}

    stored = asyncio.run(stored_account())
    if operation == "create":
        assert stored is None
    else:
        assert stored == {key: original[key] for key in ("id", "display_name", "panel_role", "yandex_enabled")}
    assert [event["id"] for event in _stored_events()] == original_event_ids
    assert "AUDIT WRITE FAILED" in caplog.text
