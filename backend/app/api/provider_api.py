import logging
import math
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import ApiError
from app.api.oauth import authenticate_access_token
from app.classroom_core.catalog import DEFAULT_CLASSROOM_ID
from app.deps import ClassroomContext, classrooms
from app.device_adapter.dto import AdapterError, DeviceDescriptor, DeviceState
from app.mode_engine.exceptions import EngineError, ModeNotFoundError
from app.observability.audit import (
    audit_request,
    commit_with_audit,
    request_actor,
    set_actor,
)
from app.observability.metrics import (
    record_failed_provider_action,
    record_provider_action,
)
from app.provider import virtual_modes
from app.provider.allowlist import (
    is_capability_allowed,
    is_property_allowed,
    is_type_allowed,
)
from app.provider.mapping import (
    to_yandex_action_capability,
    to_yandex_device,
    to_yandex_query_state,
)
from app.security.classroom_access import provider_classroom_ids
from app.security.rate_limit import provider_api_limit
from app.storage.db import get_session
from app.storage.models import OAuthGrantORM

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1.0", tags=["provider"])
_STATE_KEY_ALIASES = {"thermostat": "thermostat_mode"}
_AUDIT_INSTANCES = {
    "on", "brightness", "open", "volume", "mute", "temperature", "thermostat",
    "thermostat_mode", "fan_speed", "humidity", "illumination", "motion",
}
_AUDIT_CAPABILITY_TYPES = {
    "devices.capabilities.on_off", "devices.capabilities.range",
    "devices.capabilities.mode", "devices.capabilities.toggle",
}
_AUDIT_STATE_VALUES = {
    "auto", "cool", "heat", "fan_only", "dry", "eco", "high", "low", "medium",
    "quiet", "turbo", "detected", "not_detected", "opened", "closed",
}


class ProviderModel(BaseModel):
    """Схемы запроса платформы Яндекса.

    Лишние поля игнорируем: платформа может прислать сверх документации
    (например request_id в теле), а строгий запрет ронял action с 400
    до выполнения команды. Семантику (instance, диапазоны) проверяет
    обработчик ниже, здесь — только форма.
    """

    model_config = ConfigDict(extra="ignore")


class QueryDevice(ProviderModel):
    id: str
    custom_data: dict[str, Any] | None = None


class QueryRequest(ProviderModel):
    devices: list[QueryDevice] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _accept_body_with_payload(cls, data: Any) -> Any:
        """Симметрия к action: принять и тело без обёртки, и с ней."""
        if isinstance(data, dict) and "devices" not in data and isinstance(data.get("payload"), dict):
            return data["payload"]
        return data


class ActionState(ProviderModel):
    instance: str
    value: Any = None


class ActionCapability(ProviderModel):
    type: str
    state: ActionState


class ActionDevice(ProviderModel):
    id: str
    custom_data: dict[str, Any] | None = None
    capabilities: list[ActionCapability] = Field(default_factory=list)


class ActionPayload(ProviderModel):
    devices: list[ActionDevice] = Field(default_factory=list)


class ActionRequest(ProviderModel):
    payload: ActionPayload

    @model_validator(mode="before")
    @classmethod
    def _accept_body_without_payload(cls, data: Any) -> Any:
        """Платформа может прислать тело как у query — без обёртки payload."""
        if isinstance(data, dict) and "payload" not in data and "devices" in data:
            return {"payload": {"devices": data["devices"]}}
        return data


def _request_id(request: Request) -> str:
    return request.state.request_id or request.headers.get("X-Request-Id") or str(uuid.uuid4())


async def _require_request_id(
    x_request_id: str = Header(..., alias="X-Request-Id", min_length=1),
) -> str:
    if not x_request_id.strip():
        raise ApiError(
            "validation_error",
            "X-Request-Id обязателен.",
            {"path": "header.X-Request-Id"},
        )
    return x_request_id


async def _provider_identity(
    request: Request,
    authorization: str | None = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_session),
) -> OAuthGrantORM:
    grant = await authenticate_access_token(session, authorization)
    request.state.provider_classroom_ids = await provider_classroom_ids(grant, session)
    set_actor(
        request, actor_type="yandex", actor_id=grant.user_id,
        actor_name=grant.user_id, actor_role="voice",
    )
    return grant


def _audit_value(value: Any) -> Any:
    """Keep device values, excluding arbitrary text and nested request data."""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    if isinstance(value, str) and value in _AUDIT_STATE_VALUES:
        return value
    return {"omitted_type": type(value).__name__}


def _audit_state(state: dict[str, Any]) -> dict[str, Any]:
    return {key: _audit_value(value) for key, value in state.items() if key in _AUDIT_INSTANCES}


def _action_intent(device: ActionDevice) -> dict[str, Any]:
    commands = [
        {
            "type": capability.type if capability.type in _AUDIT_CAPABILITY_TYPES else "unsupported",
            "instance": capability.state.instance if capability.state.instance in _AUDIT_INSTANCES else "unsupported",
            "value": _audit_value(capability.state.value),
        }
        for capability in device.capabilities
    ]
    return {
        "device_id": device.id,
        "commands": commands,
        "target": {
            _STATE_KEY_ALIASES.get(command["instance"], command["instance"]): command["value"]
            for command in commands
        },
        "before": None,
        "after": None,
        "outcome": "pending",
    }


def _append_action_result(
    request: Request,
    results: list[dict[str, Any]],
    audit_results: list[dict[str, Any]],
    detail: dict[str, Any],
    result: dict[str, Any],
) -> None:
    detail["capability_results"] = [
        {
            "type": command["type"],
            "instance": command["instance"],
            "status": capability["state"]["action_result"]["status"],
            "error_code": capability["state"]["action_result"].get("error_code"),
        }
        for command, capability in zip(detail["commands"], result["capabilities"], strict=True)
    ]
    detail["outcome"] = "failure" if detail.get("error_code") else "success"
    results.append(result)
    audit_request(request, results=audit_results)


def _external_id(classroom_id: str, device_id: str) -> str:
    # Keep the original room's platform IDs stable for already linked devices.
    return device_id if classroom_id == DEFAULT_CLASSROOM_ID else f"{classroom_id}:{device_id}"


def _resolve_device(request: Request, device_id: str) -> tuple[ClassroomContext, str] | None:
    if ":" in device_id:
        classroom_id, local_id = device_id.split(":", 1)
        if classroom_id == DEFAULT_CLASSROOM_ID:
            return None
    else:
        classroom_id, local_id = DEFAULT_CLASSROOM_ID, device_id
    if classroom_id not in request.state.provider_classroom_ids:
        return None
    return classrooms[classroom_id], local_id


def _published(descriptor: DeviceDescriptor) -> bool:
    if not descriptor.enabled or not is_type_allowed(descriptor.ya_type):
        return False
    return any(
        is_capability_allowed(spec.type, spec.instance)
        for spec in descriptor.capabilities
    ) or any(
        is_property_allowed(spec.type, spec.instance)
        for spec in descriptor.properties
    )


def _public_descriptor(descriptor: DeviceDescriptor) -> DeviceDescriptor:
    result = descriptor.model_copy(deep=True)
    result.capabilities = [
        spec
        for spec in result.capabilities
        if is_capability_allowed(spec.type, spec.instance)
    ]
    result.properties = [
        spec
        for spec in result.properties
        if is_property_allowed(spec.type, spec.instance)
    ]
    return result


@router.head("", dependencies=[Depends(provider_api_limit)])
@router.head("/", dependencies=[Depends(provider_api_limit)], include_in_schema=False)
async def check() -> Response:
    """Unauthenticated liveness check used by the Smart Home platform."""
    return Response(status_code=200)


@router.get("/user/devices", dependencies=[Depends(provider_api_limit)])
async def discovery(
    request: Request,
    _required_request_id: str = Depends(_require_request_id),
    identity: OAuthGrantORM = Depends(_provider_identity),
) -> dict[str, Any]:
    audit_request(
        request, action="provider.discovery", target_type="oauth_link", target_id=identity.user_id,
    )
    devices = []
    for classroom_id in request.state.provider_classroom_ids:
        room = classrooms[classroom_id]
        descriptors = [*await room.adapter.describe(), *virtual_modes.descriptors()]
        for descriptor in descriptors:
            if not _published(descriptor):
                continue
            device = to_yandex_device(_public_descriptor(descriptor), room.id)
            device["id"] = _external_id(room.id, descriptor.id)
            if room.id != DEFAULT_CLASSROOM_ID:
                device["room"] = f"{room.name} — {device['room']}"
            devices.append(device)
    audit_request(request, outcome="success", classroom_ids=request.state.provider_classroom_ids,
                  device_ids=[device["id"] for device in devices])
    return {
        "request_id": _request_id(request),
        "payload": {"user_id": identity.user_id, "devices": devices},
    }


@router.post("/user/devices/query", dependencies=[Depends(provider_api_limit)])
async def query(
    request: Request,
    body: QueryRequest,
    _required_request_id: str = Depends(_require_request_id),
    _identity: OAuthGrantORM = Depends(_provider_identity),
) -> dict[str, Any]:
    requested = [device.id for device in body.devices]
    audit_request(
        request, action="provider.query", target_type="oauth_link", target_id=_identity.user_id,
        device_ids=requested, classroom_ids=request.state.provider_classroom_ids,
    )
    devices: list[dict[str, Any]] = []
    for device_id in requested:
        resolved = _resolve_device(request, device_id)
        if resolved is None:
            devices.append({"id": device_id, "error_code": "DEVICE_NOT_FOUND"})
            continue
        room, local_id = resolved
        virtual = virtual_modes.descriptor(local_id)
        if virtual is not None:
            devices.append({**to_yandex_query_state(virtual_modes.read_state(local_id, room.id), virtual), "id": device_id})
            continue
        descriptors = {item.id: item for item in await room.adapter.describe()}
        descriptor = descriptors.get(local_id)
        if descriptor is None or not _published(descriptor):
            devices.append({"id": device_id, "error_code": "DEVICE_NOT_FOUND"})
            continue
        state = (await room.adapter.read([local_id])).get(local_id)
        if state is None:
            devices.append({"id": device_id, "error_code": "DEVICE_UNREACHABLE"})
            continue
        devices.append({**to_yandex_query_state(state, _public_descriptor(descriptor)), "id": device_id})
    audit_request(
        request, outcome="failure" if any(device.get("error_code") for device in devices) else "success",
        results=[{"device_id": device["id"], "error_code": device.get("error_code")} for device in devices],
    )
    return {"request_id": _request_id(request), "payload": {"devices": devices}}


@router.post("/user/devices/action", dependencies=[Depends(provider_api_limit)])
async def action(
    request: Request,
    body: ActionRequest,
    _required_request_id: str = Depends(_require_request_id),
    _identity: OAuthGrantORM = Depends(_provider_identity),
) -> dict[str, Any]:
    audit_results = [_action_intent(device) for device in body.payload.devices]
    audit_request(
        request, action="provider.action", target_type="oauth_link", target_id=_identity.user_id,
        actor=request_actor(request), results=audit_results, classroom_ids=request.state.provider_classroom_ids,
    )
    results: list[dict[str, Any]] = []
    for requested, detail in zip(body.payload.devices, audit_results, strict=True):
        resolved = _resolve_device(request, requested.id)
        if resolved is None:
            _append_action_result(request, results, audit_results, detail,
                                  _failed_capabilities(requested, "DEVICE_NOT_FOUND", detail))
            continue
        room, local_id = resolved
        external_id = requested.id
        requested = requested.model_copy(update={"id": local_id})
        detail["classroom_id"] = room.id
        if virtual_modes.is_virtual(requested.id):
            detail["before"] = _audit_state(virtual_modes.read_state(requested.id, room.id).state)
            result = await _apply_mode_action(request, requested, detail, room.id)
            result["id"] = external_id
            detail["after"] = _audit_state(virtual_modes.read_state(requested.id, room.id).state)
            _append_action_result(request, results, audit_results, detail, result)
            continue
        descriptors = {item.id: item for item in await room.adapter.describe()}
        descriptor = descriptors.get(requested.id)
        # Responses use platform IDs; adapter operations use only local IDs.
        response_device = requested.model_copy(update={"id": external_id})
        if descriptor is None or not _published(descriptor):
            _append_action_result(
                request, results, audit_results, detail,
                _failed_capabilities(response_device, "DEVICE_NOT_FOUND", detail),
            )
            continue

        state = await room.adapter.read([requested.id])
        if requested.id not in state:
            _append_action_result(
                request, results, audit_results, detail,
                _failed_capabilities(response_device, "DEVICE_UNREACHABLE", detail),
            )
            continue
        detail["before"] = _audit_state(state[requested.id].state)
        detail["after"] = dict(detail["before"])
        audit_request(request, results=audit_results)

        target: dict[str, Any] = {}
        failure: str | None = None
        for capability in requested.capabilities:
            instance = capability.state.instance
            spec = next(
                (
                    item
                    for item in descriptor.capabilities
                    if item.type == capability.type
                    and item.instance == instance
                    and is_capability_allowed(item.type, item.instance)
                ),
                None,
            )
            if descriptor.managability == "readonly" or spec is None:
                failure = "INVALID_ACTION"
                break
            key = _STATE_KEY_ALIASES.get(instance, instance)
            target[key] = capability.state.value

        if failure:
            _append_action_result(
                request, results, audit_results, detail, _failed_capabilities(response_device, failure, detail),
            )
            continue
        if not target:
            _append_action_result(
                request, results, audit_results, detail,
                _failed_capabilities(response_device, "INVALID_ACTION", detail),
            )
            continue

        try:
            async with room.engine.exclusive_mutation():
                result = await room.adapter.execute(
                    requested.id,
                    DeviceState(
                        device_id=requested.id,
                        state=target,
                        updated_at=state[requested.id].updated_at,
                        source="voice",
                    ),
                )
                fresh = (await room.adapter.read([requested.id]))[requested.id]
        except AdapterError as exc:
            _append_action_result(
                request, results, audit_results, detail,
                _failed_capabilities(response_device, _platform_error(exc), detail),
            )
            continue
        except EngineError as exc:
            _append_action_result(request, results, audit_results, detail,
                                  _failed_capabilities(response_device, _mode_error(exc), detail))
            continue
        except Exception:
            logger.exception("Provider action failed for device %s", requested.id)
            _append_action_result(
                request, results, audit_results, detail,
                _failed_capabilities(response_device, "INTERNAL_ERROR", detail),
            )
            continue

        detail["after"] = _audit_state(fresh.state)
        _record_voice_action(request, requested.id, target, fresh, room.id)
        _append_action_result(
            request, results, audit_results, detail,
            {
                "id": external_id,
                "capabilities": [
                    to_yandex_action_capability(
                        capability.type,
                        capability.state.instance,
                        result.current.get(
                            _STATE_KEY_ALIASES.get(capability.state.instance, capability.state.instance),
                            capability.state.value,
                        ),
                        status="DONE",
                        updated_at=fresh.updated_at.isoformat(timespec="milliseconds").replace(
                            "+00:00", "Z"
                        ),
                    )
                    for capability in requested.capabilities
                ],
            }
        )

    audit_request(
        request, outcome="failure" if any(item["outcome"] == "failure" for item in audit_results) else "success",
        results=audit_results,
    )
    return {"request_id": _request_id(request), "payload": {"devices": results}}


async def _apply_mode_action(
    request: Request, requested: ActionDevice, audit_result: dict[str, Any] | None = None,
    classroom_id: str = DEFAULT_CLASSROOM_ID,
) -> dict[str, Any]:
    """Включение виртуального переключателя = запуск режима через движок.

    Выключение гасит только индикатор в приложении Алисы: режим остаётся
    применённым, пока не запущен другой. Ошибки движка (предусловие не
    выполнено, идёт другой запуск) уходят в платформу как action ERROR.
    """
    mode_id = virtual_modes.mode_id_of(requested.id)
    if mode_id is None:  # is_virtual() выше — защита от рассинхрона
        return _failed_capabilities(requested, "DEVICE_NOT_FOUND", audit_result)

    if not requested.capabilities:
        return _failed_capabilities(requested, "INVALID_ACTION", audit_result)
    for capability in requested.capabilities:
        if (
            capability.type != "devices.capabilities.on_off"
            or capability.state.instance != "on"
            or not isinstance(capability.state.value, bool)
        ):
            return _failed_capabilities(requested, "INVALID_ACTION", audit_result)

    desired = all(capability.state.value for capability in requested.capabilities)
    if not desired:
        try:
            async with classrooms[classroom_id].engine.exclusive_mutation():
                state = virtual_modes.deactivate(requested.id, classroom_id)
        except EngineError as exc:
            return _failed_capabilities(requested, _mode_error(exc), audit_result)
        _record_voice_action(request, requested.id, {"on": False}, state, classroom_id)
        return _mode_result(requested, state)

    try:
        run = await virtual_modes.launch(mode_id, classroom_id, requested_by=request_actor(request))
        if audit_result is not None:
            audit_result["run_id"] = run.id
            audit_result["mode_id"] = mode_id
    except ModeNotFoundError:
        return _failed_capabilities(requested, "INVALID_ACTION", audit_result)
    except EngineError as exc:
        logger.warning(
            "voice mode launch rejected: mode=%s code=%s", mode_id, exc.code
        )
        if audit_result is not None:
            audit_result["engine_error_code"] = exc.code
        return _failed_capabilities(requested, _mode_error(exc), audit_result)
    except Exception:
        logger.exception("voice mode launch failed: mode=%s", mode_id)
        return _failed_capabilities(requested, "INTERNAL_ERROR", audit_result)

    state = virtual_modes.read_state(requested.id, classroom_id)
    _record_voice_action(request, requested.id, {"on": True}, state, classroom_id)
    return _mode_result(requested, state)


def _mode_result(device: ActionDevice, state: DeviceState) -> dict[str, Any]:
    updated_at = state.updated_at.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {
        "id": device.id,
        "capabilities": [
            to_yandex_action_capability(
                capability.type,
                capability.state.instance,
                state.state.get("on", False),
                status="DONE",
                updated_at=updated_at,
            )
            for capability in device.capabilities
        ],
    }


def _mode_error(exc: EngineError) -> str:
    """Код ошибки платформы для отказа движка режимов."""
    if exc.code == "run_in_progress":
        return "DEVICE_BUSY"
    if exc.code in {
        "precondition_failed",
        "warnings_unacked",
        "preview_expired",
        "preview_stale",
        "not_found",
    }:
        # состояние изменилось / прибор не отвечает — повтор команды осмыслен
        return "INVALID_ACTION"
    return "INTERNAL_ERROR"


def _failed_capabilities(
    device: ActionDevice, error_code: str, audit_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    record_failed_provider_action(audit_result.get("classroom_id") if audit_result else None)
    if audit_result is not None:
        audit_result["error_code"] = error_code
    return {
        "id": device.id,
        "capabilities": [
            to_yandex_action_capability(
                capability.type,
                capability.state.instance,
                capability.state.value,
                status="ERROR",
                error_code=error_code,
            )
            for capability in device.capabilities
        ],
    }


def _platform_error(exc: AdapterError) -> str:
    if exc.code == "device_unavailable":
        return "DEVICE_UNREACHABLE"
    if exc.code == "device_busy":
        return "DEVICE_BUSY"
    if exc.code == "invalid_value":
        return "INVALID_VALUE"
    if exc.code == "readonly_device":
        return "INVALID_ACTION"
    return "INTERNAL_ERROR"


def _record_voice_action(
    request: Request, device_id: str, target: dict[str, Any], state: DeviceState,
    classroom_id: str = DEFAULT_CLASSROOM_ID,
) -> None:
    history = getattr(request.app.state, "voice_commands", None)
    if history is None:
        history = []
        request.app.state.voice_commands = history
    history.append(
        {
            "ts": state.updated_at.isoformat(),
            "source": "voice",
            "device_id": device_id,
            "classroom_id": classroom_id,
            "user_id": request_actor(request)["id"],
            "state": dict(state.state),
            "command": dict(target),
            "request_id": _request_id(request),
        }
    )
    del history[:-1000]
    record_provider_action(classroom_id)


@router.post("/user/unlink", dependencies=[Depends(provider_api_limit)])
async def unlink(
    request: Request,
    _required_request_id: str = Depends(_require_request_id),
    identity: OAuthGrantORM = Depends(_provider_identity),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    audit_request(
        request, action="provider.unlink", target_type="oauth_link", target_id=identity.user_id,
    )
    await session.execute(
        update(OAuthGrantORM)
        .where(OAuthGrantORM.family_id == identity.family_id)
        .values(revoked=True)
    )
    audit_request(request, outcome="success", family_revoked=True)
    await commit_with_audit(session, request)
    audit = getattr(request.app.state, "oauth_audit_events", [])
    audit.append(
        {
            "event": "linking_revoked",
            "ts": datetime.now(UTC).isoformat(),
            "user_id_masked": f"{identity.user_id[:2]}***{identity.user_id[-2:]}"
            if len(identity.user_id) > 3
            else "***",
        }
    )
    request.app.state.oauth_audit_events = audit[-1000:]
    return {"request_id": _request_id(request), "payload": {}}
