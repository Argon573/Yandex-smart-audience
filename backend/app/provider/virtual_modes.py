"""Виртуальные переключатели каталогожных режимов для Алисы.

Платформа Яндекса не знает «сценариев провайдера» — только устройства,
умения и свойства. Поэтому каждый режим каталога (Часть 3, §11) публикуется
отдельным устройством devices.types.switch с умением on_off: голосовая
команда «Алиса, включи режим лекция» приходит в /v1.0/user/devices/action
как обычный action, а мы запускаем настоящий run через ClassroomEngine —
с предусловиями, волнами применения и журналом в панели.

Выключение переключателя только гасит индикатор в приложении: режим
остаётся применённым, пока не запущен другой. Состояние переключателей
живёт рядом с модулем и не трогает адаптер симулятора (D01–D12).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.deps import classrooms
from app.classroom_core.catalog import DEFAULT_CLASSROOM_ID
from app.device_adapter.dto import CapabilitySpec, DeviceDescriptor, DeviceState
from app.mode_engine.catalog import MODES, get_mode
from app.mode_engine.exceptions import EngineError, ModeNotFoundError
from app.mode_engine.models import Run

#: зона в плане аудитории — режимам отдаём «Преподавательскую»
ZONE_ID = "Z1"

_ID_PREFIX = "MODE-"

#: голосовые имена: по ним Алиса матчит команду («включи режим лекция»)
_VOICE_NAMES = {
    "arrival": "Режим Приход",
    "lecture": "Режим Лекция",
    "hybrid": "Режим Гибрид",
    "break": "Режим Перерыв",
    "finish": "Режим Энергосбережение",
}

_DESCRIPTORS: dict[str, DeviceDescriptor] = {
    f"{_ID_PREFIX}{mode.id}": DeviceDescriptor(
        id=f"{_ID_PREFIX}{mode.id}",
        zone_id=ZONE_ID,
        name=_VOICE_NAMES.get(mode.id, f"Режим {mode.title}"),
        ya_type="devices.types.switch",
        capabilities=[
            CapabilitySpec(type="devices.capabilities.on_off", instance="on")
        ],
    )
    for mode in MODES
}

_active_modes: dict[str, tuple[str | None, datetime]] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def reset(classroom_id: str | None = None) -> None:
    """Вернуть переключатели в исходное состояние (тесты, рестарт процесса)."""
    if classroom_id is None:
        _active_modes.clear()
    else:
        _active_modes.pop(classroom_id, None)


reset()


def descriptors() -> list[DeviceDescriptor]:
    """Копии дескрипторов для discovery (их дополняет provider_api)."""
    return [item.model_copy(deep=True) for item in _DESCRIPTORS.values()]


def descriptor(device_id: str) -> DeviceDescriptor | None:
    item = _DESCRIPTORS.get(device_id)
    return item.model_copy(deep=True) if item else None


def is_virtual(device_id: str) -> bool:
    return device_id in _DESCRIPTORS


def mode_id_of(device_id: str) -> str | None:
    """MODE-lecture → lecture; для реальных приборов None."""
    if not is_virtual(device_id):
        return None
    return device_id[len(_ID_PREFIX):]


def read_state(device_id: str, classroom_id: str = DEFAULT_CLASSROOM_ID) -> DeviceState:
    mode_id = mode_id_of(device_id)
    if mode_id is None:
        raise KeyError(device_id)
    active_mode, updated_at = _active_modes.setdefault(classroom_id, (None, _now()))
    return DeviceState(
        device_id=device_id,
        state={"on": mode_id == active_mode},
        updated_at=updated_at,
        source="voice",
    )


def set_active(mode_id: str | None, classroom_id: str = DEFAULT_CLASSROOM_ID) -> None:
    """Установить единственный активный режим; None — выключить все."""
    if mode_id is not None and get_mode(mode_id) is None:
        raise KeyError(mode_id)
    old_mode, updated_at = _active_modes.get(classroom_id, (None, _now()))
    _active_modes[classroom_id] = (mode_id, _now() if mode_id != old_mode else updated_at)


def deactivate(device_id: str, classroom_id: str = DEFAULT_CLASSROOM_ID) -> DeviceState:
    """Выключить режим только если именно он активен; старый off не сбивает новый."""
    mode_id = mode_id_of(device_id)
    if mode_id is None:
        raise KeyError(device_id)
    if read_state(device_id, classroom_id).state["on"]:
        set_active(None, classroom_id)
    return read_state(device_id, classroom_id)


async def launch(
    mode_id: str, classroom_id: str, requested_by: dict[str, Any] | None = None,
) -> Run:
    """Запустить режим голосом: свежий preview + авто-подтверждение warning'ов.

    Голосом подтвердить предупреждение нельзя (платформа не передаёт
    сюда ответ «Да, Алиса»), поэтому подтверждаем их все — как это делает
    оператор кнопкой в панели. Блокирующие предусловия (read_check)
    остаются в силе: прибор не отвечает → запуск не начнётся.
    """
    if get_mode(mode_id) is None:
        raise ModeNotFoundError(mode_id)

    engine = classrooms[classroom_id].engine
    last_stale: EngineError | None = None
    for _ in range(2):  # состояние могло измениться между preview и run
        preview = await engine.preview(mode_id, classroom_id)
        ack = sorted({warning.code for warning in preview.warnings})
        try:
            run, _ = await engine.run(
                mode_id,
                classroom_id,
                preview_hash=preview.preview_hash,
                ack_warnings=ack,
                requested_by=(
                    requested_by if requested_by is not None
                    else {"id": "voice", "display_name": "Алиса", "role": "voice"}
                ),
                background=True,
            )
            set_active(mode_id, classroom_id)
            return run
        except EngineError as exc:
            if exc.code != "preview_stale":
                raise
            last_stale = exc
    assert last_stale is not None
    raise last_stale
