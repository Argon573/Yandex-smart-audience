from threading import Lock

_lock = Lock()
_provider_actions_total = 0
_provider_actions_failed = 0
_classroom_actions: dict[str, list[int]] = {}


def record_provider_action(classroom_id: str | None = None) -> None:
    global _provider_actions_total
    with _lock:
        _provider_actions_total += 1
        if classroom_id is not None:
            _classroom_actions.setdefault(classroom_id, [0, 0])[0] += 1


def record_failed_provider_action(classroom_id: str | None = None) -> None:
    global _provider_actions_failed
    with _lock:
        _provider_actions_failed += 1
        if classroom_id is not None:
            _classroom_actions.setdefault(classroom_id, [0, 0])[1] += 1


def provider_actions_total(classroom_id: str | None = None) -> int:
    with _lock:
        if classroom_id is not None:
            return _classroom_actions.get(classroom_id, [0, 0])[0]
        return _provider_actions_total


def provider_action_success_rate(classroom_id: str | None = None) -> float:
    with _lock:
        success, failed = (_classroom_actions.get(classroom_id, [0, 0]) if classroom_id is not None
                           else [_provider_actions_total, _provider_actions_failed])
        total = success + failed
        return (success / total) if total else 0.0


def reset_provider_actions() -> None:
    global _provider_actions_total, _provider_actions_failed
    with _lock:
        _provider_actions_total = 0
        _provider_actions_failed = 0
        _classroom_actions.clear()


def render_metrics() -> str:
    total = provider_actions_total()
    return (
        "# HELP provider_actions_total Successful Yandex provider device actions.\n"
        "# TYPE provider_actions_total counter\n"
        f"provider_actions_total {total}\n"
    )
