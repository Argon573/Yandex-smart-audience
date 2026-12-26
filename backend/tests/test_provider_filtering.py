"""Discovery filters unsupported device types and capability/property specs."""

from fastapi.testclient import TestClient

from app.api import provider_api
from app.classroom_core.catalog import DEFAULT_CLASSROOM_ID
from app.deps import classrooms
from app.device_adapter.dto import CapabilitySpec, DeviceDescriptor, PropertySpec


def _on_off() -> CapabilitySpec:
    return CapabilitySpec(type="devices.capabilities.on_off", instance="on")


def test_unsupported_type_and_disabled_device_are_not_published() -> None:
    unsupported = DeviceDescriptor(
        id="D99",
        zone_id="Z1",
        name="Неподдерживаемый прибор",
        ya_type="devices.types.vacuum_cleaner",
        capabilities=[_on_off()],
    )
    disabled = DeviceDescriptor(
        id="D98",
        zone_id="Z1",
        name="Отключённый прибор",
        ya_type="devices.types.light",
        capabilities=[_on_off()],
        enabled=False,
    )
    without_allowed_specs = DeviceDescriptor(
        id="D97",
        zone_id="Z1",
        name="Только неподдерживаемое умение",
        ya_type="devices.types.light",
        capabilities=[
            CapabilitySpec(type="devices.capabilities.color_setting", instance="rgb")
        ],
    )

    assert provider_api._published(unsupported) is False
    assert provider_api._published(disabled) is False
    assert provider_api._published(without_allowed_specs) is False


def test_public_descriptor_strips_unsupported_capabilities_and_properties() -> None:
    descriptor = DeviceDescriptor(
        id="D01",
        zone_id="Z1",
        name="Подсветка доски",
        ya_type="devices.types.light",
        capabilities=[
            _on_off(),
            CapabilitySpec(type="devices.capabilities.color_setting", instance="rgb"),
        ],
        properties=[
            PropertySpec(type="devices.properties.float", instance="temperature"),
            PropertySpec(type="devices.properties.float", instance="voltage"),
        ],
    )

    assert provider_api._published(descriptor) is True
    public = provider_api._public_descriptor(descriptor)
    assert [capability.type for capability in public.capabilities] == [
        "devices.capabilities.on_off"
    ]
    assert [prop.instance for prop in public.properties] == ["temperature"]


def test_discovery_excludes_unsupported_device_and_strips_capability(
    client: TestClient,
    provider_auth: dict[str, str],
    monkeypatch,
) -> None:
    adapter = classrooms[DEFAULT_CLASSROOM_ID].adapter
    original_describe = adapter.describe

    async def describe_with_unsupported() -> list[DeviceDescriptor]:
        descriptors = list(await original_describe())
        result: list[DeviceDescriptor] = []
        for descriptor in descriptors:
            if descriptor.id == "D01":
                descriptor = descriptor.model_copy(deep=True)
                descriptor.capabilities.append(
                    CapabilitySpec(type="devices.capabilities.color_setting", instance="rgb")
                )
            result.append(descriptor)
        result.append(
            DeviceDescriptor(
                id="D99",
                zone_id="Z1",
                name="Неподдерживаемый прибор",
                ya_type="devices.types.vacuum_cleaner",
                capabilities=[_on_off()],
            )
        )
        return result

    monkeypatch.setattr(adapter, "describe", describe_with_unsupported)
    response = client.get(
        "/v1.0/user/devices",
        headers={**provider_auth, "X-Request-Id": "allowlist-negative"},
    )
    assert response.status_code == 200, response.text
    devices = {item["id"]: item for item in response.json()["payload"]["devices"]}
    assert "D99" not in devices
    assert all(
        capability["type"] != "devices.capabilities.color_setting"
        for capability in devices["D01"]["capabilities"]
    )
    assert any(capability["type"] == "devices.capabilities.on_off"
               for capability in devices["D01"]["capabilities"])
