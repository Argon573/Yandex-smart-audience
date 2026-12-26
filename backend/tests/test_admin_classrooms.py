"""Admin-created classrooms: persistence, runtime isolation, access and OAuth."""

import asyncio
import re
import uuid
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.classroom_core.catalog import DEFAULT_CLASSROOM_ID as A
from app.classroom_core.catalog import SECOND_CLASSROOM_ID as B
from app.config import settings
from app.deps import classrooms, init_classroom_registry, run_repository
from app.main import app
from app.storage.db import SessionLocal
from app.storage.models import ClassroomORM
from tests.conftest import wait_for_run


@pytest.fixture
def admin(client: TestClient) -> TestClient:
    settings.APP_DEMO_ROLE = "admin"
    login = client.post("/api/v1/auth/login", json={
        "email": settings.APP_DEMO_EMAIL, "password": settings.APP_DEMO_PASSWORD,
    })
    assert login.status_code == 200, login.text
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    return client


def create_classroom(client: TestClient, name: str) -> dict:
    response = client.post("/api/v1/admin/classrooms", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def create_user(client: TestClient, **fields) -> dict:
    body = {"email": "room-teacher@example.test", "panel_role": "teacher", **fields}
    response = client.post("/api/v1/admin/users", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def login_headers(client: TestClient, account: dict) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={
        "email": account["email"], "password": account["temporary_password"],
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def stored_classroom(classroom_id: str) -> ClassroomORM | None:
    async def fetch() -> ClassroomORM | None:
        async with SessionLocal() as session:
            return await session.get(ClassroomORM, classroom_id)

    return asyncio.run(fetch())


def oauth_start(client: TestClient, account: dict, selected=None) -> httpx.Response:
    params = {
        "client_id": settings.YANDEX_CLIENT_ID, "redirect_uri": "http://localhost/callback",
        "state": "new-room-test", "scope": "classroom:control",
    }
    page = client.get("/oauth/authorize", params=params)
    assert page.status_code == 200, page.text
    flow = re.search(r'name="flow_token" value="([^"]+)"', page.text).group(1)
    data = {
        **params, "email": account["email"], "password": account["temporary_password"],
        "flow_token": flow, "consent": "true",
    }
    if selected is not None:
        data["classroom_ids"] = selected
    return client.post("/oauth/authorize", data=data, follow_redirects=False)


def exchange(client: TestClient, redirect: httpx.Response) -> dict:
    assert redirect.status_code == 302, redirect.text
    code = parse_qs(urlsplit(redirect.headers["location"]).query)["code"][0]
    response = client.post("/oauth/token", json={
        "grant_type": "authorization_code", "code": code,
        "redirect_uri": "http://localhost/callback",
        "client_id": settings.YANDEX_CLIENT_ID, "client_secret": settings.YANDEX_CLIENT_SECRET,
    })
    assert response.status_code == 200, response.text
    return response.json()


def provider_headers(tokens: dict) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {tokens['access_token']}",
        "X-Request-Id": "new-room",
    }


def test_create_classroom_is_admin_only(client: TestClient) -> None:
    anonymous = client.post(
        "/api/v1/admin/classrooms",
        headers={"Authorization": ""},
        json={"name": "Аудитория 303"},
    )
    assert anonymous.status_code == 401
    assert anonymous.json()["error"]["code"] == "unauthorized"

    denied = client.post("/api/v1/admin/classrooms", json={"name": "Аудитория 303"})
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"
    assert set(classrooms) == {A, B}
    assert not any(room.name == "Аудитория 303" for room in classrooms.values())


def test_admin_creates_persistent_audited_classroom_available_immediately(admin: TestClient) -> None:
    created = create_classroom(admin, "  Аудитория   303  ")
    classroom_id = created["id"]
    assert created["name"] == "Аудитория 303"
    assert uuid.UUID(classroom_id)
    assert classroom_id not in {A, B}
    assert created["state_version"] == 12

    listed = admin.get("/api/v1/classrooms?limit=200").json()
    assert listed["total"] == 3
    assert [(item["id"], item["name"]) for item in listed["items"]] == [
        (A, "Аудитория 301"), (B, "Аудитория 302"), (classroom_id, "Аудитория 303"),
    ]
    plan = admin.get(f"/api/v1/classrooms/{classroom_id}").json()
    assert plan["id"] == classroom_id
    assert plan["name"] == "Аудитория 303"
    assert plan["device_count"] == 12

    row = stored_classroom(classroom_id)
    assert row is not None
    assert row.name == "Аудитория 303"
    assert row.adapter_kind == "simulator"
    assert row.created_by == settings.APP_DEMO_EMAIL

    events = admin.get(
        "/api/v1/admin/audit", params={"action": "classroom.created"}
    ).json()["items"]
    assert len(events) == 1
    assert events[0]["target_id"] == classroom_id
    assert events[0]["target_type"] == "classroom"
    assert events[0]["actor_type"] == "panel"
    assert events[0]["actor_id"] == settings.APP_DEMO_EMAIL
    assert events[0]["details"]["name"] == "Аудитория 303"


def test_create_classroom_validates_name_and_rejects_duplicates(admin: TestClient) -> None:
    bad_payloads = [
        ({"name": ""}, 400),
        ({"name": "   "}, 422),
        ({"name": "А"}, 422),
        ({"name": "x" * 81}, 422),
        ({"name": "Аудитория 304", "adapter_kind": "real"}, 400),
    ]
    for payload, status in bad_payloads:
        response = admin.post("/api/v1/admin/classrooms", json=payload)
        assert response.status_code == status, (payload, response.text)

    existing = admin.post("/api/v1/admin/classrooms", json={"name": "  аудитория 301 "})
    assert existing.status_code == 409
    assert existing.json()["error"]["code"] == "already_exists"

    created = create_classroom(admin, "Аудитория 303")
    duplicate = admin.post("/api/v1/admin/classrooms", json={"name": " АУДИТОРИЯ 303 "})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "already_exists"

    assert admin.get("/api/v1/classrooms?limit=200").json()["total"] == 3
    assert classrooms[created["id"]].name == "Аудитория 303"
    assert len(classrooms) == 3


def test_new_classroom_simulator_and_runs_are_isolated(admin: TestClient) -> None:
    classroom_id = create_classroom(admin, "Аудитория 303")["id"]
    before_a = admin.get(f"/api/v1/classrooms/{A}").json()
    before_b = admin.get(f"/api/v1/classrooms/{B}").json()

    command = admin.post(f"/api/v1/classrooms/{classroom_id}/devices/D05/commands", json={
        "commands": [{
            "type": "devices.capabilities.on_off", "instance": "on", "value": False,
        }],
    })
    assert command.status_code == 200, command.text
    assert admin.get(f"/api/v1/classrooms/{classroom_id}/devices/D05").json()["state"]["on"] is False
    assert admin.get(f"/api/v1/classrooms/{A}").json() == before_a
    assert admin.get(f"/api/v1/classrooms/{B}").json() == before_b

    fault = admin.post(
        f"/api/v1/operator/classrooms/{classroom_id}/simulator/faults",
        json={"device_id": "D02", "kind": "unavailable"},
    )
    assert fault.status_code == 201, fault.text
    assert admin.get(
        f"/api/v1/operator/classrooms/{classroom_id}/adapter/health"
    ).json()["status"] == "degraded"
    assert admin.get(f"/api/v1/operator/classrooms/{A}/adapter/health").json()["status"] == "ok"
    assert admin.post(f"/api/v1/operator/classrooms/{classroom_id}/simulator/reset").status_code == 200
    assert admin.get(
        f"/api/v1/operator/classrooms/{classroom_id}/adapter/health"
    ).json()["status"] == "ok"

    planned = admin.post(f"/api/v1/classrooms/{classroom_id}/modes/arrival/preview")
    assert planned.status_code == 200, planned.text
    preview = planned.json()
    run = admin.post(f"/api/v1/classrooms/{classroom_id}/runs", json={
        "mode_id": "arrival", "preview_hash": preview["preview_hash"],
        "ack_warnings": [warning["code"] for warning in preview["warnings"]],
    })
    assert run.status_code == 201, run.text
    assert wait_for_run(admin, run.json()["id"])["status"] == "applied"
    assert admin.get(f"/api/v1/runs?classroom_id={classroom_id}").json()["total"] == 1
    assert admin.get(f"/api/v1/runs?classroom_id={A}").json()["total"] == 0
    assert admin.get(f"/api/v1/runs?classroom_id={B}").json()["total"] == 0


def test_new_classroom_survives_registry_reload(admin: TestClient) -> None:
    classroom_id = create_classroom(admin, "Аудитория 303")["id"]
    command = admin.post(f"/api/v1/classrooms/{classroom_id}/devices/D05/commands", json={
        "commands": [{
            "type": "devices.capabilities.on_off", "instance": "on", "value": False,
        }],
    })
    assert command.status_code == 200, command.text

    async def reload_registry() -> None:
        async with SessionLocal() as session:
            row = await session.get(ClassroomORM, classroom_id)
            assert row is not None and row.name == "Аудитория 303"
        old_context = classrooms.pop(classroom_id)
        await old_context.engine.shutdown()
        await init_classroom_registry()
        assert classroom_id in classrooms
        assert classrooms[classroom_id].name == "Аудитория 303"
        states = await classrooms[classroom_id].adapter.read()
        assert states["D05"].state["on"] is True  # fresh simulator state after reload

    asyncio.run(reload_registry())
    detail = admin.get(f"/api/v1/classrooms/{classroom_id}/devices/D05")
    assert detail.status_code == 200, detail.text
    assert detail.json()["state"]["on"] is True
    assert admin.get(f"/api/v1/classrooms/{classroom_id}").json()["name"] == "Аудитория 303"


def test_new_classroom_access_and_oauth_discovery_are_scoped(admin: TestClient) -> None:
    classroom_id = create_classroom(admin, "Аудитория 303")["id"]
    account = create_user(
        admin, email="newroom@example.test", yandex_enabled=True,
        classroom_ids=[classroom_id],
    )
    teacher_headers = login_headers(admin, account)
    visible = admin.get("/api/v1/classrooms", headers=teacher_headers).json()
    assert [item["id"] for item in visible["items"]] == [classroom_id]
    assert admin.get(f"/api/v1/classrooms/{classroom_id}", headers=teacher_headers).status_code == 200
    assert admin.get(f"/api/v1/classrooms/{A}", headers=teacher_headers).status_code == 403

    no_access = create_user(admin, email="no-new-room@example.test")
    no_access_headers = login_headers(admin, no_access)
    assert admin.get(
        f"/api/v1/classrooms/{classroom_id}", headers=no_access_headers
    ).status_code == 403

    updated = admin.patch(
        f"/api/v1/admin/users/{account['id']}",
        json={"classroom_ids": [A, classroom_id]},
    )
    assert updated.status_code == 200, updated.text
    page = oauth_start(admin, account)
    assert page.status_code == 200, page.text
    assert "Аудитория 301" in page.text and "Аудитория 303" in page.text
    assert account["temporary_password"] not in page.text
    nonce = re.search(r'name="consent_token" value="([^"]+)"', page.text).group(1)
    approved = admin.post("/oauth/authorize/consent", data={
        "consent_token": nonce, "classroom_ids": [classroom_id], "consent": "true",
    }, follow_redirects=False)
    tokens = exchange(admin, approved)
    devices = admin.get(
        "/v1.0/user/devices", headers=provider_headers(tokens)
    ).json()["payload"]["devices"]
    assert len(devices) == 17
    assert all(device["id"].startswith(f"{classroom_id}:") for device in devices)
    assert all(device["custom_data"]["classroom_id"] == classroom_id for device in devices)

    action = admin.post("/v1.0/user/devices/action", headers=provider_headers(tokens), json={
        "devices": [{"id": f"{classroom_id}:D05", "capabilities": [{
            "type": "devices.capabilities.on_off", "state": {"instance": "on", "value": False},
        }]}],
    })
    assert action.status_code == 200, action.text
    result = action.json()["payload"]["devices"][0]["capabilities"][0]["state"]["action_result"]
    assert result["status"] == "DONE"
    assert admin.get(f"/api/v1/classrooms/{classroom_id}/devices/D05").json()["state"]["on"] is False
    assert admin.get(f"/api/v1/classrooms/{A}/devices/D05").json()["state"]["on"] is True


@pytest.mark.asyncio
async def test_concurrent_same_name_creation_has_single_winner() -> None:
    settings.APP_DEMO_ROLE = "admin"
    await run_repository.init_db()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        login = await client.post("/api/v1/auth/login", json={
            "email": settings.APP_DEMO_EMAIL, "password": settings.APP_DEMO_PASSWORD,
        })
        assert login.status_code == 200, login.text
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        responses = await asyncio.gather(*[
            client.post("/api/v1/admin/classrooms", headers=headers, json={"name": "Аудитория 303"})
            for _ in range(2)
        ])
    assert sorted(response.status_code for response in responses) == [201, 409]

    async def custom_names() -> list[str]:
        async with SessionLocal() as session:
            rows = await session.scalars(
                select(ClassroomORM.name).where(ClassroomORM.name == "Аудитория 303")
            )
            return list(rows)

    assert await custom_names() == ["Аудитория 303"]
