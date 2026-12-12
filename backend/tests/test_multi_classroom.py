"""Isolation and authorization across panel, simulator, persistence and OAuth."""

import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import create_async_engine

from app.classroom_core.catalog import DEFAULT_CLASSROOM_ID as A
from app.classroom_core.catalog import SECOND_CLASSROOM_ID as B
from app.config import settings
from app.deps import classrooms, run_repository
from app.main import app
from app.mode_engine.engine import ClassroomEngine
from app.storage.db import SessionLocal, ensure_classroom_access_columns
from app.storage.models import OAuthGrantORM
from tests.conftest import wait_for_run


@pytest.fixture
def admin(client):
    settings.APP_DEMO_ROLE = "admin"
    login = client.post("/api/v1/auth/login", json={
        "email": settings.APP_DEMO_EMAIL, "password": settings.APP_DEMO_PASSWORD,
    })
    assert login.status_code == 200, login.text
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    return client


def create_user(client, ids, *, email="rooms@example.test", role="teacher"):
    response = client.post("/api/v1/admin/users", json={
        "email": email, "panel_role": role, "yandex_enabled": True, "classroom_ids": ids,
    })
    assert response.status_code == 201, response.text
    return response.json()


def login_headers(client, account):
    response = client.post("/api/v1/auth/login", json={
        "email": account["email"], "password": account["temporary_password"],
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def preview(client, room, mode="arrival", **kwargs):
    response = client.post(f"/api/v1/classrooms/{room}/modes/{mode}/preview", **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def launch(client, room, *, key=None, mode="arrival", **kwargs):
    planned = preview(client, room, mode, **kwargs)
    headers = {**kwargs.pop("headers", {}), **({"Idempotency-Key": key} if key else {})}
    response = client.post(f"/api/v1/classrooms/{room}/runs", headers=headers, json={
        "mode_id": mode, "preview_hash": planned["preview_hash"],
        "ack_warnings": [item["code"] for item in planned["warnings"]],
    }, **kwargs)
    assert response.status_code == 201, response.text
    return response.json()


def oauth_start(client, account, selected=None):
    params = {"client_id": settings.YANDEX_CLIENT_ID, "redirect_uri": "http://localhost/callback",
              "state": "rooms-test", "scope": "classroom:control"}
    page = client.get("/oauth/authorize", params=params)
    assert page.status_code == 200, page.text
    flow = re.search(r'name="flow_token" value="([^"]+)"', page.text).group(1)
    data = {**params, "email": account["email"], "password": account["temporary_password"],
            "flow_token": flow, "consent": "true"}
    if selected is not None:
        data["classroom_ids"] = selected
    return client.post("/oauth/authorize", data=data, follow_redirects=False)


def exchange(client, redirect):
    assert redirect.status_code == 302, redirect.text
    code = parse_qs(urlsplit(redirect.headers["location"]).query)["code"][0]
    response = client.post("/oauth/token", json={
        "grant_type": "authorization_code", "code": code, "redirect_uri": "http://localhost/callback",
        "client_id": settings.YANDEX_CLIENT_ID, "client_secret": settings.YANDEX_CLIENT_SECRET,
    })
    assert response.status_code == 200, response.text
    return response.json()


def provider_headers(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}", "X-Request-Id": "multi-room"}


def provider_action(client, tokens, device_id, value=True, custom_data=None):
    response = client.post("/v1.0/user/devices/action", headers=provider_headers(tokens), json={
        "devices": [{"id": device_id, "custom_data": custom_data, "capabilities": [{
            "type": "devices.capabilities.on_off", "state": {"instance": "on", "value": value},
        }]}],
    })
    assert response.status_code == 200, response.text
    return response.json()["payload"]["devices"][0]


def action_result(device):
    return device["capabilities"][0]["state"]["action_result"]


def test_admin_catalog_and_pagination(admin):
    response = admin.get("/api/v1/classrooms").json()
    assert {room["id"] for room in response["items"]} == {A, B}
    assert response["total"] == 2
    assert admin.get("/api/v1/classrooms?limit=1&offset=1").json()["items"][0]["id"] == B
    assert admin.get(f"/api/v1/classrooms/{B}").json()["name"] == "Аудитория 302"
    assert admin.get(f"/api/v1/room?classroom_id={B}").json()["id"] == B
    assert admin.get("/api/v1/classrooms?limit=-1").status_code == 400


def test_new_accounts_deny_by_default(admin):
    response = admin.post("/api/v1/admin/users", json={"email": "no-rooms@example.test"})
    assert response.status_code == 201
    account = response.json()
    assert account["classroom_ids"] == []
    headers = login_headers(admin, account)
    assert admin.get("/api/v1/classrooms", headers=headers).json()["total"] == 0
    assert admin.get("/api/v1/runs", headers=headers).json()["total"] == 0
    assert admin.get(f"/api/v1/classrooms/{A}", headers=headers).status_code == 403


@pytest.mark.parametrize("ids", [["unknown"], [A, A]])
def test_admin_rejects_bad_room_assignments(admin, ids):
    account = create_user(admin, [A])
    response = admin.patch(f"/api/v1/admin/users/{account['id']}", json={"classroom_ids": ids})
    assert response.status_code == 422
    assert admin.get("/api/v1/admin/users").json()["items"][0]["classroom_ids"] == [A]
    assert admin.post("/api/v1/admin/users", json={
        "email": "bad-rooms@example.test", "classroom_ids": ids,
    }).status_code == 422


def test_access_change_applies_without_new_login(admin):
    account = create_user(admin, [B])
    headers = login_headers(admin, account)
    assert admin.get("/api/v1/auth/me", headers=headers).json()["classroom_ids"] == [B]
    assert admin.get("/api/v1/classrooms", headers=headers).json()["items"][0]["id"] == B
    assert admin.get(f"/api/v1/classrooms/{A}", headers=headers).status_code == 403
    updated = admin.patch(f"/api/v1/admin/users/{account['id']}", json={"classroom_ids": [A]})
    assert updated.status_code == 200
    assert admin.get(f"/api/v1/classrooms/{B}", headers=headers).status_code == 403
    assert admin.get(f"/api/v1/classrooms/{A}", headers=headers).status_code == 200
    assert admin.patch(f"/api/v1/admin/users/{account['id']}", headers=headers,
                       json={"classroom_ids": [A, B]}).status_code == 403


@pytest.mark.parametrize("suffix", ["", "/state", "/devices/D05", "/devices/D05/history", "/modes", "/modes/arrival"])
def test_room_read_endpoints_enforce_acl(admin, suffix):
    account = create_user(admin, [B])
    headers = login_headers(admin, account)
    assert admin.get(f"/api/v1/classrooms/{A}{suffix}", headers=headers).status_code == 403
    assert admin.get(f"/api/v1/classrooms/missing{suffix}", headers=headers).status_code == 404


def test_operator_mutations_enforce_room_acl(admin):
    account = create_user(admin, [B], role="operator")
    headers = login_headers(admin, account)
    endpoints = [
        (f"/api/v1/operator/classrooms/{A}/simulator/reset", None),
        (f"/api/v1/operator/classrooms/{A}/simulator/occupancy", {"detected": True}),
        (f"/api/v1/operator/classrooms/{A}/simulator/faults", {"device_id": "D05", "kind": "unavailable"}),
        (f"/api/v1/classrooms/{A}/devices/D05/commands", {"commands": []}),
        (f"/api/v1/classrooms/{A}/modes/arrival/preview", None),
        (f"/api/v1/classrooms/{A}/runs", {"mode_id": "arrival", "preview_hash": "0" * 32}),
    ]
    for path, body in endpoints:
        assert admin.post(path, headers=headers, json=body).status_code == 403, path
    assert admin.get(f"/api/v1/operator/summary?classroom_id={A}", headers=headers).status_code == 403
    assert admin.get(f"/api/v1/operator/classrooms/{B}/summary", headers=headers).status_code == 200


def test_device_fault_presence_reset_isolation(admin):
    before_a = admin.get(f"/api/v1/classrooms/{A}").json()
    command = admin.post(f"/api/v1/classrooms/{B}/devices/D05/commands", json={
        "commands": [{"type": "devices.capabilities.on_off", "instance": "on", "value": False}],
    })
    assert command.status_code == 200
    fault = admin.post(f"/api/v1/operator/classrooms/{B}/simulator/faults",
                       json={"device_id": "D05", "kind": "unavailable"}).json()
    assert admin.post(f"/api/v1/operator/classrooms/{B}/simulator/occupancy",
                      json={"detected": True, "presence_minutes": 9}).status_code == 200
    assert admin.get(f"/api/v1/classrooms/{A}").json() == before_a
    assert admin.get(f"/api/v1/operator/classrooms/{A}/adapter/health").json()["status"] == "ok"
    assert admin.get(f"/api/v1/operator/classrooms/{B}/adapter/health").json()["status"] == "degraded"
    assert admin.delete(f"/api/v1/operator/classrooms/{A}/simulator/faults/{fault['id']}").status_code == 200
    assert admin.get(f"/api/v1/operator/classrooms/{B}/simulator/faults").json()["total"] == 1
    assert admin.post(f"/api/v1/operator/classrooms/{B}/simulator/reset").status_code == 200
    assert admin.get(f"/api/v1/classrooms/{A}").json() == before_a
    assert classrooms[B].adapter.presence_minutes == 0


def test_legacy_fault_delete_resolves_owning_room_before_authorizing(admin):
    fault = admin.post(f"/api/v1/operator/classrooms/{B}/simulator/faults",
                       json={"device_id": "D05", "kind": "unavailable"}).json()
    account = create_user(admin, [A], role="operator")
    headers = login_headers(admin, account)
    assert admin.delete(f"/api/v1/operator/simulator/faults/{fault['id']}", headers=headers).status_code == 403
    assert admin.delete(f"/api/v1/operator/simulator/faults/{fault['id']}?classroom_id={A}", headers=headers).status_code == 403
    assert admin.get(f"/api/v1/operator/classrooms/{B}/simulator/faults").json()["total"] == 1
    assert admin.delete(f"/api/v1/operator/simulator/faults/{fault['id']}").status_code == 200


@pytest.mark.parametrize("expire_before_delete", [False, True])
def test_legacy_fault_delete_remains_idempotent_for_second_room_operator(admin, expire_before_delete):
    fault = admin.post(f"/api/v1/operator/classrooms/{B}/simulator/faults",
                       json={"device_id": "D05", "kind": "unavailable"}).json()
    account = create_user(admin, [B], role="operator")
    headers = login_headers(admin, account)
    if expire_before_delete:
        stored_fault = next(item for item in classrooms[B].adapter.list_faults() if item.id == fault["id"])
        stored_fault.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    for _ in range(2):
        response = admin.delete(f"/api/v1/operator/simulator/faults/{fault['id']}", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["active"] is False


def test_runs_idempotency_history_and_reset_are_room_scoped(admin):
    first = launch(admin, A, key="same-key")
    wait_for_run(admin, first["id"])
    second = launch(admin, B, key="same-key")
    wait_for_run(admin, second["id"])
    assert first["id"] != second["id"]
    assert admin.get(f"/api/v1/runs?classroom_id={A}").json()["total"] == 1
    assert admin.get(f"/api/v1/runs?classroom_id={B}").json()["items"][0]["classroom_id"] == B
    assert admin.get(f"/api/v1/operator/classrooms/{B}/summary").json()["runs"]["applied"] == 1
    classrooms[B].engine.clear_runs()  # persisted data must still be counted/reset
    reset = admin.post(f"/api/v1/operator/classrooms/{B}/simulator/reset").json()
    assert reset["runs_cleared"] == 1
    assert admin.get(f"/api/v1/runs/{first['id']}").status_code == 200
    assert admin.get(f"/api/v1/runs/{second['id']}").status_code == 404
    assert admin.get("/api/v1/admin/audit", params={"action": "run.finished"}).json()["total"] == 2


def test_run_details_steps_sse_and_history_cannot_bypass_acl(admin):
    run = launch(admin, A)
    wait_for_run(admin, run["id"])
    account = create_user(admin, [B])
    headers = login_headers(admin, account)
    assert admin.get("/api/v1/runs", headers=headers).json()["total"] == 0
    assert admin.get(f"/api/v1/runs?classroom_id={A}", headers=headers).status_code == 403
    for suffix in ["", "/steps", "/events"]:
        assert admin.get(f"/api/v1/runs/{run['id']}{suffix}", headers=headers).status_code == 403
    assert not classrooms[A].engine._subscribers


def test_oauth_selection_page_is_password_free_and_single_use(admin):
    account = create_user(admin, [A, B])
    page = oauth_start(admin, account)
    assert page.status_code == 200
    assert "Аудитория 301" in page.text and "Аудитория 302" in page.text
    assert account["temporary_password"] not in page.text
    assert 'name="password"' not in page.text
    nonce = re.search(r'name="consent_token" value="([^"]+)"', page.text).group(1)
    form = {"consent_token": nonce, "classroom_ids": [B], "consent": "true"}
    approved = admin.post("/oauth/authorize/consent", data=form, follow_redirects=False)
    tokens = exchange(admin, approved)
    discovery = admin.get("/v1.0/user/devices", headers=provider_headers(tokens)).json()["payload"]["devices"]
    assert len(discovery) == 17
    assert all(item["id"].startswith(f"{B}:") for item in discovery)
    assert all(item["custom_data"]["classroom_id"] == B for item in discovery)
    assert admin.post("/oauth/authorize/consent", data=form).status_code == 400


@pytest.mark.parametrize("selected", [["unknown"], [A, A], [B]])
def test_oauth_rejects_unauthorized_or_duplicate_selection(admin, selected):
    account = create_user(admin, [A])
    assert oauth_start(admin, account, selected).status_code == 403


def test_oauth_selection_rechecks_revoked_permissions(admin):
    account = create_user(admin, [A, B])
    page = oauth_start(admin, account)
    nonce = re.search(r'name="consent_token" value="([^"]+)"', page.text).group(1)
    admin.patch(f"/api/v1/admin/users/{account['id']}", json={"classroom_ids": [A]})
    rejected = admin.post("/oauth/authorize/consent", data={
        "consent_token": nonce, "classroom_ids": [B], "consent": "true",
    })
    assert rejected.status_code == 403


def test_provider_ids_commands_modes_and_custom_data_are_isolated(admin):
    account = create_user(admin, [A, B])
    tokens = exchange(admin, oauth_start(admin, account, [A, B]))
    devices = admin.get("/v1.0/user/devices", headers=provider_headers(tokens)).json()["payload"]["devices"]
    assert len(devices) == len({device["id"] for device in devices}) == 34
    result = provider_action(admin, tokens, f"{B}:D05", False, {"classroom_id": A})
    assert result["id"] == f"{B}:D05" and action_result(result)["status"] == "DONE"
    assert admin.get(f"/api/v1/classrooms/{A}/devices/D05").json()["state"]["on"] is True
    assert admin.get(f"/api/v1/classrooms/{B}/devices/D05").json()["state"]["on"] is False
    mode = provider_action(admin, tokens, f"{B}:MODE-arrival")
    assert action_result(mode)["status"] == "DONE"
    runs = admin.get(f"/api/v1/runs?classroom_id={B}").json()
    wait_for_run(admin, runs["items"][0]["id"])
    states = admin.post("/v1.0/user/devices/query", headers=provider_headers(tokens), json={
        "devices": [{"id": "MODE-arrival"}, {"id": f"{B}:MODE-arrival"}],
    }).json()["payload"]["devices"]
    assert states[0]["capabilities"][0]["state"]["value"] is False
    assert states[1]["capabilities"][0]["state"]["value"] is True
    assert admin.get(f"/api/v1/operator/classrooms/{A}/summary").json()["voice"]["actions_total"] == 0
    assert admin.get(f"/api/v1/operator/classrooms/{B}/summary").json()["voice"]["actions_total"] == 2
    assert admin.get(f"/api/v1/assistant/voice-commands?classroom_id={A}").json()["total"] == 0
    assert admin.get(f"/api/v1/assistant/voice-commands?classroom_id={B}").json()["total"] == 2


def test_provider_never_uses_custom_data_as_authority(admin):
    account = create_user(admin, [A, B])
    tokens = exchange(admin, oauth_start(admin, account, [B]))
    denied = provider_action(admin, tokens, "D05", False, {"classroom_id": B})
    assert action_result(denied)["error_code"] == "DEVICE_NOT_FOUND"
    denied = provider_action(admin, tokens, f"{A}:D05", False)
    assert action_result(denied)["error_code"] == "DEVICE_NOT_FOUND"
    query = admin.post("/v1.0/user/devices/query", headers=provider_headers(tokens), json={
        "devices": [{"id": "D05", "custom_data": {"classroom_id": B}}],
    }).json()["payload"]["devices"]
    assert query == [{"id": "D05", "error_code": "DEVICE_NOT_FOUND"}]


def test_oauth_refresh_preserves_selection_and_live_acl(admin):
    account = create_user(admin, [A, B])
    tokens = exchange(admin, oauth_start(admin, account, [B]))
    refreshed = admin.post("/oauth/token", json={
        "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
        "client_id": settings.YANDEX_CLIENT_ID, "client_secret": settings.YANDEX_CLIENT_SECRET,
    }).json()
    assert len(admin.get("/v1.0/user/devices", headers=provider_headers(refreshed)).json()["payload"]["devices"]) == 17
    admin.patch(f"/api/v1/admin/users/{account['id']}", json={"classroom_ids": [A]})
    assert admin.get("/v1.0/user/devices", headers=provider_headers(tokens)).json()["payload"]["devices"] == []
    assert admin.get("/v1.0/user/devices", headers=provider_headers(refreshed)).json()["payload"]["devices"] == []
    assert action_result(provider_action(admin, refreshed, f"{B}:D05"))["error_code"] == "DEVICE_NOT_FOUND"


def test_new_permissions_do_not_expand_an_existing_yandex_consent(admin):
    account = create_user(admin, [A])
    tokens = exchange(admin, oauth_start(admin, account, [A]))
    admin.patch(f"/api/v1/admin/users/{account['id']}", json={"classroom_ids": [A, B]})
    devices = admin.get("/v1.0/user/devices", headers=provider_headers(tokens)).json()["payload"]["devices"]
    assert len(devices) == 17
    assert all(device["custom_data"]["classroom_id"] == A for device in devices)
    assert action_result(provider_action(admin, tokens, f"{B}:D05"))["error_code"] == "DEVICE_NOT_FOUND"


def test_consent_requires_at_least_one_room_and_explicit_confirmation(admin):
    account = create_user(admin, [A, B])
    page = oauth_start(admin, account)
    nonce = re.search(r'name="consent_token" value="([^"]+)"', page.text).group(1)
    assert admin.post("/oauth/authorize/consent", data={
        "consent_token": nonce, "consent": "true",
    }).status_code == 403
    page = oauth_start(admin, account)
    nonce = re.search(r'name="consent_token" value="([^"]+)"', page.text).group(1)
    assert admin.post("/oauth/authorize/consent", data={
        "consent_token": nonce, "classroom_ids": [A],
    }).status_code == 403


@pytest.mark.parametrize("update", [{"active": False}, {"yandex_enabled": False}, None])
def test_disabling_or_deleting_account_revokes_existing_yandex_tokens(admin, update):
    account = create_user(admin, [B])
    tokens = exchange(admin, oauth_start(admin, account, [B]))
    if update is None:
        response = admin.delete(f"/api/v1/admin/users/{account['id']}")
    else:
        response = admin.patch(f"/api/v1/admin/users/{account['id']}", json=update)
    assert response.status_code in {200, 204}
    assert admin.get("/v1.0/user/devices", headers=provider_headers(tokens)).status_code == 401
    refreshed = admin.post("/oauth/token", json={
        "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
        "client_id": settings.YANDEX_CLIENT_ID, "client_secret": settings.YANDEX_CLIENT_SECRET,
    })
    assert refreshed.status_code == 400


def test_nonadmin_cannot_inspect_or_revoke_another_yandex_link(admin):
    account = create_user(admin, [A])
    other = create_user(admin, [A], email="other@example.test", role="operator")
    tokens = exchange(admin, oauth_start(admin, account, [A]))
    headers = login_headers(admin, other)
    assert admin.get("/api/v1/assistant/link", headers=headers).json()["linked"] is False
    assert admin.post("/api/v1/assistant/link/revoke", headers=headers).status_code == 200
    assert admin.get("/v1.0/user/devices", headers=provider_headers(tokens)).status_code == 200


def test_legacy_yandex_grants_remain_limited_to_original_room_after_refresh(admin):
    account = create_user(admin, [A, B])
    tokens = exchange(admin, oauth_start(admin, account, [A]))

    async def make_legacy():
        async with SessionLocal() as session:
            await session.execute(update(OAuthGrantORM).where(
                OAuthGrantORM.user_id == account["email"],
                OAuthGrantORM.kind.in_(["access", "refresh"]),
            ).values(classroom_ids=None))
            await session.commit()

    asyncio.run(make_legacy())
    refreshed = admin.post("/oauth/token", json={
        "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
        "client_id": settings.YANDEX_CLIENT_ID, "client_secret": settings.YANDEX_CLIENT_SECRET,
    })
    assert refreshed.status_code == 200, refreshed.text
    for issued in (tokens, refreshed.json()):
        devices = admin.get("/v1.0/user/devices", headers=provider_headers(issued)).json()["payload"]["devices"]
        assert len(devices) == 17
        assert all(device["custom_data"]["classroom_id"] == A for device in devices)
        assert action_result(provider_action(admin, issued, f"{B}:D05"))["error_code"] == "DEVICE_NOT_FOUND"


def test_voice_history_enforces_both_classroom_access_and_teacher_identity(admin):
    teacher = create_user(admin, [A, B])
    other = create_user(admin, [A, B], email="second-teacher@example.test")
    operator = create_user(admin, [A], email="room-operator@example.test", role="operator")
    own_tokens = exchange(admin, oauth_start(admin, teacher, [A, B]))
    other_tokens = exchange(admin, oauth_start(admin, other, [A, B]))
    for tokens in (own_tokens, other_tokens):
        for device_id in ("D05", f"{B}:D05"):
            assert action_result(provider_action(admin, tokens, device_id, False))["status"] == "DONE"

    headers = login_headers(admin, teacher)
    for room in (A, B):
        response = admin.get(f"/api/v1/assistant/voice-commands?classroom_id={room}", headers=headers)
        assert response.status_code == 200
        history = response.json()
        assert history["total"] == 1
        assert history["items"][0]["user_id"] == teacher["email"]
        assert history["items"][0]["classroom_id"] == room

    headers = login_headers(admin, operator)
    assert admin.get(f"/api/v1/assistant/voice-commands?classroom_id={A}", headers=headers).json()["total"] == 2
    assert admin.get(f"/api/v1/assistant/voice-commands?classroom_id={B}", headers=headers).status_code == 403


@pytest.mark.parametrize("phase", ["consent", "code"])
def test_revoking_link_also_cancels_own_pending_authorization(admin, phase):
    account = create_user(admin, [A, B], role="operator")
    pending = oauth_start(admin, account, None if phase == "consent" else [B])
    headers = login_headers(admin, account)
    assert admin.post("/api/v1/assistant/link/revoke", headers=headers).status_code == 200
    if phase == "consent":
        assert pending.status_code == 200
        nonce = re.search(r'name="consent_token" value="([^"]+)"', pending.text).group(1)
        response = admin.post("/oauth/authorize/consent", data={
            "consent_token": nonce, "classroom_ids": [B], "consent": "true",
        }, follow_redirects=False)
    else:
        assert pending.status_code == 302
        code = parse_qs(urlsplit(pending.headers["location"]).query)["code"][0]
        response = admin.post("/oauth/token", json={
            "grant_type": "authorization_code", "code": code, "redirect_uri": "http://localhost/callback",
            "client_id": settings.YANDEX_CLIENT_ID, "client_secret": settings.YANDEX_CLIENT_SECRET,
        })
    assert response.status_code == 400, response.text


@pytest.mark.asyncio
async def test_parallel_runs_and_voice_commands_only_lock_their_own_room(monkeypatch, provider_auth):
    settings.APP_DEMO_ROLE = "admin"
    await run_repository.init_db()
    engine_a, engine_b = classrooms[A].engine, classrooms[B].engine
    started, release = asyncio.Event(), asyncio.Event()
    original = engine_a._execute_steps

    async def blocked(run, mode):
        started.set()
        await release.wait()
        return await original(run, mode)

    monkeypatch.setattr(engine_a, "_execute_steps", blocked)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        login = await client.post("/api/v1/auth/login", json={
            "email": settings.APP_DEMO_EMAIL, "password": settings.APP_DEMO_PASSWORD,
        })
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

        async def run_in(room):
            planned = (await client.post(f"/api/v1/classrooms/{room}/modes/arrival/preview")).json()
            return await client.post(f"/api/v1/classrooms/{room}/runs", json={
                "mode_id": "arrival", "preview_hash": planned["preview_hash"], "ack_warnings": [],
            }, headers={"Idempotency-Key": "parallel-key"})

        try:
            first = await run_in(A)
            assert first.status_code == 201, first.text
            await asyncio.wait_for(started.wait(), 2)
            second = await run_in(B)
            assert second.status_code == 201, second.text
            await asyncio.wait_for(asyncio.gather(*list(engine_b._tasks)), 3)
            assert (await run_repository.get_run(second.json()["id"])).status == "applied"
            for device_id, value in [("D05", False), ("MODE-arrival", False), ("MODE-break", True)]:
                voice = await client.post("/v1.0/user/devices/action", headers={
                    **provider_auth, "X-Request-Id": "busy-room",
                }, json={"devices": [{"id": device_id, "capabilities": [{
                    "type": "devices.capabilities.on_off", "state": {"instance": "on", "value": value},
                }]}]})
                assert action_result(voice.json()["payload"]["devices"][0])["error_code"] == "DEVICE_BUSY"
            command = await client.post(f"/api/v1/classrooms/{B}/devices/D05/commands", json={
                "commands": [{"type": "devices.capabilities.on_off", "instance": "on", "value": False}],
            })
            assert command.status_code == 200
            assert (await client.post(f"/api/v1/operator/classrooms/{A}/simulator/reset")).status_code == 409
            assert (await client.post(f"/api/v1/operator/classrooms/{B}/simulator/reset")).status_code == 200
            assert (await run_repository.get_run(first.json()["id"])).status == "running"
        finally:
            release.set()
            await engine_a.shutdown()
            await engine_b.shutdown()


@pytest.mark.asyncio
async def test_sse_rechecks_access_before_emitting_after_revocation(monkeypatch):
    settings.APP_DEMO_ROLE = "admin"
    await run_repository.init_db()
    engine = classrooms[B].engine
    release, snapshot_emitted = asyncio.Event(), asyncio.Event()
    original_execute = engine._execute_steps

    async def delayed(run, mode):
        await release.wait()
        return await original_execute(run, mode)

    from app.api import runs
    original_format = runs._sse_event

    def observe(event_type, data):
        if event_type == "run.current":
            snapshot_emitted.set()
        return original_format(event_type, data)

    monkeypatch.setattr(engine, "_execute_steps", delayed)
    monkeypatch.setattr(runs, "_sse_event", observe)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        login = await client.post("/api/v1/auth/login", json={
            "email": settings.APP_DEMO_EMAIL, "password": settings.APP_DEMO_PASSWORD,
        })
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        account = (await client.post("/api/v1/admin/users", json={
            "email": "stream@example.test", "classroom_ids": [B],
        })).json()
        login = await client.post("/api/v1/auth/login", json={
            "email": account["email"], "password": account["temporary_password"],
        })
        user_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        planned = (await client.post(f"/api/v1/classrooms/{B}/modes/arrival/preview")).json()
        created = await client.post(f"/api/v1/classrooms/{B}/runs", json={
            "mode_id": "arrival", "preview_hash": planned["preview_hash"], "ack_warnings": [],
        })
        run_id = created.json()["id"]
        stream_task = asyncio.create_task(client.get(f"/api/v1/runs/{run_id}/events", headers=user_headers))
        try:
            await asyncio.wait_for(snapshot_emitted.wait(), 2)
            updated = await client.patch(f"/api/v1/admin/users/{account['id']}", json={"classroom_ids": []})
            assert updated.status_code == 200
            release.set()
            result = await asyncio.wait_for(stream_task, 3)
            assert "event: run.current" in result.text
            assert "event: step.updated" not in result.text
            assert "event: run.finished" not in result.text
            assert run_id not in engine._subscribers
        finally:
            release.set()
            if not stream_task.done():
                stream_task.cancel()
                await asyncio.gather(stream_task, return_exceptions=True)
            await engine.shutdown()


@pytest.mark.asyncio
async def test_scoped_recovery_and_persisted_idempotency():
    room_a, room_b = classrooms[A], classrooms[B]
    await run_repository.init_db()
    for room in (room_a, room_b):
        planned = await room.engine.preview("arrival", room.id)
        run, _ = await room.engine.run("arrival", room.id, preview_hash=planned.preview_hash,
                                       idempotency_key="restart-key")
        run.status = "running"
        await run_repository.update_run(run)
    replacement = ClassroomEngine(room_b.adapter, room_b.repository)
    assert await replacement.recover_interrupted_runs() == 1
    assert (await run_repository.list_runs(classroom_id=A))[0][0].status == "running"
    persisted = (await run_repository.list_runs(classroom_id=B))[0][0]
    replay, created = await replacement.run("arrival", B, preview_hash=persisted.preview_hash,
                                            idempotency_key="restart-key")
    assert not created and replay.id == persisted.id
    assert replay.error_code == "run_interrupted"


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["save_run", "update_run"])
@pytest.mark.parametrize("claimed_classroom", [A, B])
async def test_scoped_repository_rejects_cross_room_writes_and_forged_ownership(operation, claimed_classroom):
    room = classrooms[B]
    await run_repository.init_db()
    planned = await room.engine.preview("arrival", B)
    run, _ = await room.engine.run("arrival", B, preview_hash=planned.preview_hash)
    before = await room.repository.get_run(run.id)
    assert before is not None
    forged = before.model_copy(update={"classroom_id": claimed_classroom, "status": "failed"})
    with pytest.raises(ValueError, match="scoped classroom repository"):
        await getattr(classrooms[A].repository, operation)(forged)
    after = await room.repository.get_run(run.id)
    assert after.model_dump() == before.model_dump()
    assert await classrooms[A].repository.get_run(run.id) is None


@pytest.mark.asyncio
async def test_legacy_db_access_migration_is_idempotent(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}")
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE TABLE teacher_accounts (id TEXT PRIMARY KEY)"))
            await conn.execute(text("CREATE TABLE oauth_grants (token_hash TEXT PRIMARY KEY)"))
            await conn.execute(text("INSERT INTO teacher_accounts VALUES ('old-account')"))
            await conn.execute(text("INSERT INTO oauth_grants VALUES ('old-grant')"))
            await ensure_classroom_access_columns(conn)
            await ensure_classroom_access_columns(conn)
            value = (await conn.execute(text("SELECT classroom_ids FROM teacher_accounts"))).scalar_one()
            assert json.loads(value) == [A]
            assert (await conn.execute(text("SELECT classroom_ids FROM oauth_grants"))).scalar_one() is None
    finally:
        await engine.dispose()
