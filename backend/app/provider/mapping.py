from typing import Any

from app.device_adapter.dto import (
    CapabilitySpec,
    DeviceDescriptor,
    DeviceState,
    PropertySpec,
)

_ROOM_NAMES = {
    "Z1": "Преподавательская",
    "Z2": "Студенческая",
    "Z3": "Сервисная",
}

#: единицы измерения float-свойств по списку функций платформы умного дома
_FLOAT_UNITS = {
    "temperature": "unit.temperature.celsius",
    "humidity": "unit.percent",
    "illumination": "unit.illumination.lux",
}

#: допустимые события event-свойств (та же причина, что и у режимов mode)
_EVENT_VALUES = {
    "motion": ("detected", "not_detected"),
    "open": ("opened", "closed"),
}


def _capability_parameters(capability: CapabilitySpec) -> dict[str, Any]:
    """Параметры умения discovery-ответа Яндекса.

    Внутри адаптера min/max/precision и supported_modes лежат плоско — на них
    опирается валидация execute(). На выходе они сворачиваются в range/modes
    по схеме платформы умного дома, иначе устройство отклоняется на discovery.
    """
    source = dict(capability.parameters or {})
    if capability.type == "devices.capabilities.range":
        range_object = {
            key: source.pop(key) for key in ("min", "max", "precision") if key in source
        }
        parameters: dict[str, Any] = {"instance": capability.instance}
        if "unit" in source:
            parameters["unit"] = source.pop("unit")
        parameters.update(source)
        parameters["range"] = range_object
        return parameters
    if capability.type == "devices.capabilities.mode":
        modes = source.pop("supported_modes", None) or source.pop("modes", None) or []
        return {
            "instance": capability.instance,
            "modes": [{"value": value} for value in modes],
            **source,
        }
    return {"instance": capability.instance, **source}


def _property_parameters(prop: PropertySpec) -> dict[str, Any]:
    """Параметры свойства: instance обязателен, float требует unit, event — events."""
    if prop.parameters:
        return dict(prop.parameters)
    if prop.type == "devices.properties.float":
        unit = _FLOAT_UNITS.get(prop.instance)
        return {"instance": prop.instance, **({"unit": unit} if unit else {})}
    if prop.type == "devices.properties.event":
        values = _EVENT_VALUES.get(prop.instance, ())
        parameters: dict[str, Any] = {"instance": prop.instance}
        if values:
            parameters["events"] = [{"value": value} for value in values]
        return parameters
    return {"instance": prop.instance}


def to_yandex_device(descriptor: DeviceDescriptor, classroom_id: str = "") -> dict[str, Any]:
    """Маппинг DeviceDescriptor → устройство discovery-ответа Яндекса (Часть 2 §5.1)."""
    device: dict[str, Any] = {
        "id": descriptor.id,
        "name": descriptor.name,
        "type": descriptor.ya_type,
        "status_info": {"reportable": True},
        "device_info": {"manufacturer": "Smart Classroom", "model": descriptor.id},
        "room": _ROOM_NAMES.get(descriptor.zone_id, descriptor.zone_id),
        "custom_data": {"classroom_id": classroom_id, "zone_id": descriptor.zone_id},
    }
    if descriptor.capabilities:
        device["capabilities"] = [
            {
                "type": capability.type,
                "retrievable": capability.retrievable,
                "parameters": _capability_parameters(capability),
            }
            for capability in descriptor.capabilities
        ]
    if descriptor.properties:
        device["properties"] = [
            {
                "type": prop.type,
                "parameters": _property_parameters(prop),
            }
            for prop in descriptor.properties
        ]
    return device


def _timestamp(state: DeviceState) -> str:
    return state.updated_at.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def to_yandex_query_state(
    state: DeviceState, descriptor: DeviceDescriptor
) -> dict[str, Any]:
    """Маппинг актуального состояния в формат query Yandex Smart Home."""
    capabilities: list[dict[str, Any]] = []
    for spec in descriptor.capabilities:
        key = "thermostat_mode" if spec.instance == "thermostat" else spec.instance
        if key not in state.state:
            continue
        capabilities.append(
            {
                "type": spec.type,
                "state": {
                    "instance": spec.instance,
                    "value": state.state[key],
                    "updated_at": _timestamp(state),
                },
            }
        )

    properties: list[dict[str, Any]] = []
    for spec in descriptor.properties:
        if spec.instance not in state.state:
            continue
        properties.append(
            {
                "type": spec.type,
                "state": {
                    "instance": spec.instance,
                    "value": state.state[spec.instance],
                    "updated_at": _timestamp(state),
                },
            }
        )
    result: dict[str, Any] = {"id": state.device_id}
    if capabilities:
        result["capabilities"] = capabilities
    if properties:
        result["properties"] = properties
    if not state.reachable:
        result["error_code"] = "DEVICE_UNREACHABLE"
    return result


def to_yandex_action_capability(
    capability_type: str,
    instance: str,
    value: Any,
    *,
    status: str,
    error_code: str | None = None,
    updated_at: str | None = None,
) -> dict[str, Any]:
    state: dict[str, Any] = {"instance": instance, "value": value}
    if updated_at:
        state["updated_at"] = updated_at
    action_result: dict[str, Any] = {"status": status}
    if error_code:
        action_result["error_code"] = error_code
    state["action_result"] = action_result
    return {"type": capability_type, "state": state}


def to_yandex_action_result(device_id: str, applied: bool) -> dict[str, Any]:
    """Compatibility helper retained for callers from the initial scaffold."""
    status = "DONE" if applied else "ERROR"
    return {
        "id": device_id,
        "capabilities": [
            to_yandex_action_capability(
                "devices.capabilities.on_off", "on", applied, status=status
            )
        ],
    }
