import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import ApiError
from app.api.oauth import authenticate_access_token
from app.device_adapter.dto import AdapterError, DeviceDescriptor, DeviceState
from app.deps import in_memory_adapter
from app.mode_engine.exceptions import EngineError, ModeNotFoundError
from app.observability.metrics import record_failed_provider_action, record_provider_action
from app.provider import virtual_modes
from app.provider.allowlist import is_capability_allowed, is_property_allowed, is_type_allowed
from app.provider.mapping import (
    to_yandex_action_capability,
    to_yandex_device,
    to_yandex_query_state,
)
from app.security.rate_limit import provider_api_limit
from app.storage.db import get_session
from app.storage.models import OAuthGrantORM

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1.0", tags=["provider"])
CLASSROOM_ID = "9f1b6a2e-0000-4000-8000-000000000001"
_STATE_KEY_ALIASES = {"thermostat": "thermostat_mode"}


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
    authorization: str | None = Header(default=None, alias="Authorization"),
    session: AsyncSession = Depends(get_session),
) -> OAuthGrantORM:
    return await authenticate_access_token(session, authorization)


async def _descriptors() -> dict[str, DeviceDescriptor]:
    return {device.id: device for device in await in_memory_adapter.describe()}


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
    descriptors = await in_memory_adapter.describe()
    devices = []
    for descriptor in descriptors:
        if not _published(descriptor):
            continue
        public_descriptor = _public_descriptor(descriptor)
        devices.append(to_yandex_device(public_descriptor, CLASSROOM_ID))
    # виртуальные переключатели режимов («Алиса, включи режим лекция»)
    for descriptor in virtual_modes.descriptors():
        if not _published(descriptor):
            continue
        devices.append(to_yandex_device(_public_descriptor(descriptor), CLASSROOM_ID))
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
    descriptors = await _descriptors()
    requested = [device.id for device in body.devices]
    states = await in_memory_adapter.read(requested)
    devices: list[dict[str, Any]] = []
    for device_id in requested:
        virtual = virtual_modes.descriptor(device_id)
        if virtual is not None:
            devices.append(to_yandex_query_state(virtual_modes.read_state(device_id), virtual))
            continue
        descriptor = descriptors.get(device_id)
        if descriptor is None or not _published(descriptor):
            devices.append({"id": device_id, "error_code": "DEVICE_NOT_FOUND"})
            continue
        state = states.get(device_id)
        if state is None:
            devices.append({"id": device_id, "error_code": "DEVICE_UNREACHABLE"})
            continue
        devices.append(to_yandex_query_state(state, _public_descriptor(descriptor)))
    return {"request_id": _request_id(request), "payload": {"devices": devices}}


@router.post("/user/devices/action", dependencies=[Depends(provider_api_limit)])
async def action(
    request: Request,
    body: ActionRequest,
    _required_request_id: str = Depends(_require_request_id),
    _identity: OAuthGrantORM = Depends(_provider_identity),
) -> dict[str, Any]:
    descriptors = await _descriptors()
    results: list[dict[str, Any]] = []
    for requested in body.payload.devices:
        if virtual_modes.is_virtual(requested.id):
            results.append(await _apply_mode_action(request, requested))
            continue
        descriptor = descriptors.get(requested.id)
        if descriptor is None or not _published(descriptor):
            results.append(_failed_capabilities(requested, "DEVICE_NOT_FOUND"))
            continue

        state = await in_memory_adapter.read([requested.id])
        if requested.id not in state:
            results.append(_failed_capabilities(requested, "DEVICE_UNREACHABLE"))
            continue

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
            results.append(_failed_capabilities(requested, failure))
            continue
        if not target:
            results.append(_failed_capabilities(requested, "INVALID_ACTION"))
            continue

        try:
            result = await in_memory_adapter.execute(
                requested.id,
                DeviceState(
                    device_id=requested.id,
                    state=target,
                    updated_at=state[requested.id].updated_at,
                    source="voice",
                ),
            )
        except AdapterError as exc:
            results.append(_failed_capabilities(requested, _platform_error(exc)))
            continue
        except Exception:
            results.append(_failed_capabilities(requested, "INTERNAL_ERROR"))
            continue

        fresh = (await in_memory_adapter.read([requested.id]))[requested.id]
        _record_voice_action(request, requested.id, target, fresh)
        results.append(
            {
                "id": requested.id,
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

    return {"request_id": _request_id(request), "payload": {"devices": results}}


async def _apply_mode_action(request: Request, requested: ActionDevice) -> dict[str, Any]:
    """Включение виртуального переключателя = запуск режима через движок.

    Выключение гасит только индикатор в приложении Алисы: режим остаётся
    применённым, пока не запущен другой. Ошибки движка (предусловие не
    выполнено, идёт другой запуск) уходят в платформу как action ERROR.
    """
    mode_id = virtual_modes.mode_id_of(requested.id)
    if mode_id is None:  # is_virtual() выше — защита от рассинхрона
        return _failed_capabilities(requested, "DEVICE_NOT_FOUND")

    if not requested.capabilities:
        return _failed_capabilities(requested, "INVALID_ACTION")
    for capability in requested.capabilities:
        if (
            capability.type != "devices.capabilities.on_off"
            or capability.state.instance != "on"
            or not isinstance(capability.state.value, bool)
        ):
            return _failed_capabilities(requested, "INVALID_ACTION")

    desired = all(capability.state.value for capability in requested.capabilities)
    if not desired:
        state = virtual_modes.set_on(requested.id, False)
        _record_voice_action(request, requested.id, {"on": False}, state)
        return _mode_result(requested, state)

    try:
        await virtual_modes.launch(mode_id, CLASSROOM_ID)
    except ModeNotFoundError:
        return _failed_capabilities(requested, "INVALID_ACTION")
    except EngineError as exc:
        logger.warning(
            "voice mode launch rejected: mode=%s code=%s", mode_id, exc.code
        )
        return _failed_capabilities(requested, _mode_error(exc))
    except Exception:
        logger.exception("voice mode launch failed: mode=%s", mode_id)
        return _failed_capabilities(requested, "INTERNAL_ERROR")

    state = virtual_modes.set_on(requested.id, True)
    _record_voice_action(request, requested.id, {"on": True}, state)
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


def _failed_capabilities(device: ActionDevice, error_code: str) -> dict[str, Any]:
    record_failed_provider_action()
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
    request: Request, device_id: str, target: dict[str, Any], state: DeviceState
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
            "state": dict(state.state),
            "command": dict(target),
            "request_id": _request_id(request),
        }
    )
    del history[:-1000]
    record_provider_action()


@router.post("/user/unlink", dependencies=[Depends(provider_api_limit)])
async def unlink(
    request: Request,
    _required_request_id: str = Depends(_require_request_id),
    identity: OAuthGrantORM = Depends(_provider_identity),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    await session.execute(
        update(OAuthGrantORM)
        .where(OAuthGrantORM.family_id == identity.family_id)
        .values(revoked=True)
    )
    await session.commit()
    audit = getattr(request.app.state, "oauth_audit_events", [])
    audit.append(
        {
            "event": "linking_revoked",
            "ts": datetime.now(timezone.utc).isoformat(),
            "user_id_masked": f"{identity.user_id[:2]}***{identity.user_id[-2:]}"
            if len(identity.user_id) > 3
            else "***",
        }
    )
    request.app.state.oauth_audit_events = audit[-1000:]
    return {"request_id": _request_id(request), "payload": {}}
