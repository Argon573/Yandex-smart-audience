"""Persistent, bounded audit records without request bodies or credentials.

Handlers annotate explicit business facts. DB mutations can commit their event
in the same transaction; middleware covers reads, denials and rollback paths.
"""

from __future__ import annotations

import logging
import math
from datetime import UTC, datetime
from itertools import islice
from time import perf_counter
from typing import Any
from uuid import uuid4

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.storage.db import SessionLocal
from app.storage.models import AuditEventORM

logger = logging.getLogger(__name__)

_SECRET_KEYS = ("password", "passwd", "secret", "token", "authorization", "cookie", "credential")
_ACTIONS = {
    "login": "auth.login", "refresh": "auth.refresh", "logout": "auth.logout", "me": "auth.me",
    "list_users": "user.list", "create_user": "user.created", "update_user": "user.updated",
    "reset_password": "user.password_reset", "delete_user": "user.deleted", "list_audit": "audit.viewed",
    "create_classroom": "classroom.created",
    "device_command": "device.command", "preview_mode": "mode.preview", "create_run": "run.requested",
    "inject_fault": "operator.fault_created", "delete_fault": "operator.fault_removed",
    "set_occupancy": "operator.occupancy_changed", "reset_simulator": "operator.simulator_reset",
    "authorize": "oauth.opened", "authorize_submit": "oauth.authorize", "token": "oauth.token",
    "revoke": "oauth.revoke", "revoke_link": "assistant.link_revoked", "discovery": "provider.discovery",
    "query": "provider.query", "action": "provider.action", "unlink": "provider.unlink",
}


def safe_details(value: Any, depth: int = 0) -> Any:
    """Defense in depth: callers must still pass only explicit safe fields."""
    # Bound the entire tree as well as individual fields/collections. An Any
    # command value can otherwise multiply the per-level limits exponentially.
    remaining = 16_384

    def clean(item: Any, level: int) -> Any:
        nonlocal remaining
        if level > 7 or remaining <= 0:
            return "[truncated]"
        remaining -= 8
        if isinstance(item, dict):
            result = {}
            for key, child in islice(item.items(), 100):
                key = str(key)
                if any(secret in key.casefold() for secret in _SECRET_KEYS) or key.casefold() in {
                    "code", "flow", "oauth_state", "redirect_uri",
                }:
                    continue
                if remaining <= 0:
                    result["_truncated"] = True
                    break
                key = key[:128]
                remaining -= len(key)
                result[key] = clean(child, level + 1)
            if len(item) > 100:
                result["_truncated"] = True
            return result
        if isinstance(item, (list, tuple)):
            result = []
            for child in item[:100]:
                if remaining <= 0:
                    break
                result.append(clean(child, level + 1))
            if len(item) > len(result):
                result.append({"truncated_items": len(item) - len(result)})
            return result
        if isinstance(item, str):
            text = item[:min(2048, max(0, remaining))]
            remaining -= len(text)
            return text
        if item is None or isinstance(item, (bool, int)):
            return item
        if isinstance(item, float):
            return item if math.isfinite(item) else None
        if isinstance(item, datetime):
            return item.isoformat()
        return "[unsupported]"

    return clean(value, depth)


def _context(request: Request) -> dict[str, Any]:
    return request.scope.setdefault("state", {}).setdefault("audit", {})


def set_actor(
    request: Request, *, actor_type: str, actor_id: str,
    actor_name: str = "", actor_role: str = "",
) -> None:
    _context(request)["actor"] = {
        "actor_type": actor_type[:16], "actor_id": actor_id[:254],
        "actor_name": (actor_name or actor_id)[:254], "actor_role": actor_role[:32],
    }


def request_actor(request: Request) -> dict[str, Any]:
    actor = _context(request).get("actor", {})
    return {
        "id": actor.get("actor_id", ""), "display_name": actor.get("actor_name", ""),
        "role": actor.get("actor_role", ""), "actor_type": actor.get("actor_type", "anonymous"),
        "request_id": str(getattr(request.state, "request_id", ""))[:128],
    }


def audit_request(
    request: Request, *, action: str | None = None, target_type: str | None = None,
    target_id: str | None = None, outcome: str | None = None, **details: Any,
) -> None:
    context = _context(request)
    for key, value in (("action", action), ("target_type", target_type), ("target_id", target_id), ("outcome", outcome)):
        if value is not None:
            context[key] = value
    context.setdefault("details", {}).update(safe_details(details))


def _request_event(request: Request, status_code: int) -> AuditEventORM:
    context = _context(request)
    endpoint = request.scope.get("endpoint")
    endpoint_name = getattr(endpoint, "__name__", "request")
    route = request.scope.get("route")
    # A route template excludes query strings, OAuth codes and arbitrary paths.
    path = getattr(route, "path", "[unmatched]")
    params = request.path_params
    target_type, target_id = "", ""
    for key, kind in (("userId", "user"), ("deviceId", "device"), ("runId", "run"), ("modeId", "mode"), ("faultId", "fault"), ("classroomId", "classroom")):
        if key in params:
            target_type, target_id = kind, str(params[key])
            break
    return AuditEventORM(
        occurred_at=datetime.now(UTC),
        **context.get("actor", {"actor_type": "anonymous", "actor_id": "", "actor_name": "", "actor_role": ""}),
        action=str(context.get("action", _ACTIONS.get(endpoint_name, "http.request")))[:96],
        target_type=str(context.get("target_type", target_type))[:32],
        target_id=str(context.get("target_id", target_id))[:254],
        outcome="failure" if status_code >= 400 else context.get("outcome", "success"),
        http_method=request.method[:8], path=path[:256], status_code=status_code,
        request_id=str(getattr(request.state, "request_id", ""))[:128],
        # Do not trust caller-supplied X-Forwarded-For as an authenticated address.
        client_ip=(request.client.host if request.client else "")[:64],
        duration_ms=max(0, int((perf_counter() - context.get("started", perf_counter())) * 1000)),
        details=safe_details(context.get("details", {})),
    )


async def commit_with_audit(session: AsyncSession, request: Request, *, status_code: int = 200) -> None:
    """Fail atomically with a DB mutation; no independent session or lock."""
    session.add(_request_event(request, status_code))
    await session.commit()
    _context(request)["persisted"] = True


class AuditMiddleware:
    """Audit API responses without consuming bodies or buffering SSE streams."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if (
            scope["type"] != "http" or scope.get("method") in {"OPTIONS", "HEAD"}
            or not (path.startswith(("/api/", "/oauth/", "/v1.0/")) or path == "/admin")
        ):
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        state = scope.setdefault("state", {})
        state.setdefault("request_id", (request.headers.get("X-Request-Id") or str(uuid4()))[:128])
        context = _context(request)
        context["started"] = perf_counter()
        recorded = False

        async def record(status: int) -> None:
            nonlocal recorded
            if recorded or context.get("persisted"):
                return
            recorded = True
            try:
                async with SessionLocal() as session:
                    session.add(_request_event(request, status))
                    await session.commit()
            except Exception:
                # External device effects cannot be rolled back. Never turn an
                # executed command into a retryable error because audit failed.
                logger.exception("AUDIT WRITE FAILED request_id=%s status=%s", state["request_id"], status)

        async def audited_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                await record(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, audited_send)
        except Exception:
            audit_request(request, outcome="failure", error_code="internal_error")
            await record(500)
            raise
