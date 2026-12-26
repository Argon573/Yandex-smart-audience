from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.observability.audit import audit_request, commit_with_audit, set_actor
from app.security.accounts import find_account
from app.security.passwords import verify_password
from app.security.rate_limit import (
    oauth_authorize_get_limit,
    oauth_authorize_post_limit,
    oauth_revoke_limit,
    oauth_token_limit,
)
from app.storage.db import SessionLocal, get_session
from app.storage.models import OAuthGrantORM

router = APIRouter(prefix="/oauth", tags=["oauth"])
Session = Annotated[AsyncSession, Depends(get_session)]
ACCESS_TTL_SECONDS = 3600
AUTH_CODE_TTL_SECONDS = 60
SCOPE = "classroom:control"

_AUTH_PAGE_STYLE = """
    :root { color-scheme: light; }
    * { box-sizing: border-box; }
    html { -webkit-text-size-adjust: 100%; }
    body {
      margin: 0;
      min-height: 100vh;
      min-height: 100dvh;
      padding: 24px 16px calc(24px + env(safe-area-inset-bottom));
      display: flex;
      align-items: center;
      justify-content: center;
      font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      line-height: 1.45;
      color: #1f2430;
      background:
        radial-gradient(circle at 15% 0%, #ede9fe 0, transparent 45%),
        radial-gradient(circle at 100% 100%, #e0e7ff 0, transparent 40%),
        #f6f5fb;
    }
    .card {
      width: 100%;
      max-width: 440px;
      padding: clamp(22px, 5vw, 34px);
      border: 1px solid rgba(109, 40, 217, .12);
      border-radius: 26px;
      background: #fff;
      box-shadow: 0 18px 50px rgba(47, 31, 87, .12);
    }
    .card.wide { max-width: 560px; }
    .brand {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      margin-bottom: 18px;
      padding: 6px 11px;
      border-radius: 999px;
      background: #f1ebff;
      color: #5b21b6;
      font-size: 11px;
      font-weight: 700;
      letter-spacing: .08em;
      text-transform: uppercase;
    }
    .brand-mark {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 22px;
      height: 22px;
      border-radius: 8px;
      background: #6d28d9;
      color: #fff;
      font-size: 13px;
      letter-spacing: 0;
    }
    h1 {
      margin: 0;
      font-size: clamp(24px, 5vw, 30px);
      line-height: 1.15;
      letter-spacing: -.02em;
    }
    .lead {
      margin: 10px 0 24px;
      color: #6b7280;
      font-size: 15px;
    }
    form { display: grid; gap: 16px; }
    .field { display: grid; gap: 7px; font-size: 14px; font-weight: 600; color: #374151; }
    .field input[type="email"], .field input[type="password"] {
      width: 100%;
      min-height: 50px;
      padding: 13px 15px;
      border: 1px solid #d8d5e3;
      border-radius: 14px;
      background: #faf9fe;
      color: #1f2430;
      font: inherit;
      font-size: 16px;
      font-weight: 400;
      outline: none;
      transition: border-color .15s, box-shadow .15s, background .15s;
    }
    .field input:focus {
      border-color: #7c3aed;
      background: #fff;
      box-shadow: 0 0 0 4px rgba(124, 58, 237, .13);
    }
    .consent {
      display: flex;
      align-items: flex-start;
      gap: 11px;
      padding: 13px 14px;
      border-radius: 14px;
      background: #f7f5ff;
      color: #4b5563;
      font-size: 13px;
      font-weight: 400;
      cursor: pointer;
    }
    .consent input {
      width: 20px;
      height: 20px;
      margin: 0;
      flex: 0 0 auto;
      accent-color: #6d28d9;
    }
    button[type="submit"] {
      width: 100%;
      min-height: 52px;
      padding: 14px 18px;
      border: 0;
      border-radius: 15px;
      background: linear-gradient(135deg, #7c3aed, #6d28d9);
      color: #fff;
      font: inherit;
      font-size: 16px;
      font-weight: 700;
      cursor: pointer;
      box-shadow: 0 8px 20px rgba(109, 40, 217, .22);
      transition: transform .1s, filter .15s;
    }
    button[type="submit"]:hover { filter: brightness(1.04); }
    button[type="submit"]:active { transform: translateY(1px); }
    .note {
      margin: 18px 0 0;
      color: #8b8fa3;
      font-size: 12px;
      text-align: center;
    }
    .options { display: grid; gap: 10px; }
    .option {
      display: flex;
      align-items: center;
      gap: 12px;
      min-height: 54px;
      padding: 13px 15px;
      border: 1px solid #e4e0f0;
      border-radius: 16px;
      background: #faf9fe;
      color: #1f2430;
      font-size: 15px;
      font-weight: 600;
      cursor: pointer;
      transition: border-color .15s, background .15s;
    }
    .option:has(input:checked) {
      border-color: #8b5cf6;
      background: #f5f0ff;
    }
    .option input {
      width: 20px;
      height: 20px;
      margin: 0;
      flex: 0 0 auto;
      accent-color: #6d28d9;
    }
    @media (max-width: 420px) {
      body { padding: 14px 12px calc(18px + env(safe-area-inset-bottom)); align-items: flex-start; }
      .card { padding: 22px 18px; border-radius: 22px; }
      .lead { margin-bottom: 20px; }
    }
"""

LOGIN_PAGE = """
<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Вход — Умная аудитория</title>
  <style>__AUTH_STYLE__</style>
</head>
<body>
  <main class="card">
    <div class="brand"><span class="brand-mark">✦</span> Умная аудитория</div>
    <h1>Вход для подключения Алисы</h1>
    <p class="lead">Войдите локальной учётной записью, чтобы выбрать доступные аудитории для Алисы.</p>
    <form method="post" action="/oauth/authorize">
      <input type="hidden" name="client_id" value="{client_id}">
      <input type="hidden" name="redirect_uri" value="{redirect_uri}">
      <input type="hidden" name="state" value="{state}">
      <input type="hidden" name="scope" value="{scope}">
      <input type="hidden" name="flow_token" value="{flow_token}">
      <label class="field">Email
        <input type="email" name="email" required autocomplete="username" inputmode="email" placeholder="teacher@university.ru">
      </label>
      <label class="field">Пароль
        <input type="password" name="password" required autocomplete="current-password" placeholder="Введите пароль">
      </label>
      <label class="consent">
        <input type="checkbox" name="consent" value="true" required>
        <span>Разрешаю подключение Алисы к доступным мне аудиториям</span>
      </label>
      <button type="submit">Войти и разрешить</button>
    </form>
    <p class="note">Данные вводятся на сервере Умной аудитории. Пароль не передаётся в Яндекс.</p>
  </main>
</body>
</html>
"""


class TokenRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    grant_type: str
    code: str | None = None
    redirect_uri: str | None = None
    refresh_token: str | None = None
    client_id: str | None = None
    client_secret: str | None = None


class RevokeRequest(BaseModel):
    token: str = ""
    token_type_hint: str = ""
    client_id: str | None = None
    client_secret: str | None = None


def _now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    # SQLite strips timezone info from DateTime(timezone=True) columns.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _configured_client(client_id: str | None, client_secret: str | None) -> bool:
    return bool(
        settings.YANDEX_CLIENT_ID
        and settings.YANDEX_CLIENT_SECRET
        and hmac.compare_digest(client_id or "", settings.YANDEX_CLIENT_ID)
        and hmac.compare_digest(client_secret or "", settings.YANDEX_CLIENT_SECRET)
    )


def _basic_client_credentials(authorization: str | None) -> tuple[str, str] | None:
    if not authorization or not authorization.lower().startswith("basic "):
        return None
    import base64

    try:
        raw = base64.b64decode(authorization.split(" ", 1)[1], validate=True).decode()
        client_id, separator, client_secret = raw.partition(":")
        if not separator:
            raise ValueError("Missing client secret separator")
        return client_id, client_secret
    except (ValueError, UnicodeDecodeError):
        raise _client_error("invalid_client", 401) from None


def _redirect_allowed(uri: str) -> bool:
    return uri in {
        item.strip()
        for item in settings.YANDEX_REDIRECT_URIS.split(",")
        if item.strip()
    }


def _with_query(uri: str, params: dict[str, str]) -> str:
    parts = urlsplit(uri)
    replaced = set(params)
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key not in replaced
    ]
    query.extend(params.items())
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def _safe_template(value: str) -> str:
    return value.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def _client_error(code: str, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": code})


@router.get(
    "/authorize",
    response_class=HTMLResponse,
    dependencies=[Depends(oauth_authorize_get_limit)],
)
async def authorize(
    request: Request,
    client_id: str = "",
    redirect_uri: str = "",
    state: str = "",
    response_type: str = "code",
    scope: str = SCOPE,
) -> str:
    audit_request(request, action="oauth.opened", target_type="oauth_link", target_id="yandex")
    if response_type != "code" or not client_id or not state or len(state) > 1024:
        raise _client_error("invalid_request")
    if not settings.YANDEX_CLIENT_ID or not hmac.compare_digest(client_id, settings.YANDEX_CLIENT_ID):
        raise _client_error("invalid_client", 401)
    if not _redirect_allowed(redirect_uri):
        raise _client_error("invalid_redirect_uri")
    if scope != SCOPE:
        raise _client_error("unsupported_scope")
    flow_token = secrets.token_urlsafe(32)
    now = _now()
    async with SessionLocal() as session:
        session.add(
            OAuthGrantORM(
                token_hash=_hash(flow_token),
                kind="flow",
                family_id=str(uuid4()),
                client_id=client_id,
                user_id="",
                redirect_uri=redirect_uri,
                state=state,
                scope=scope,
                expires_at=now + timedelta(minutes=10),
                revoked=False,
                consumed=False,
                created_at=now,
            )
        )
        audit_request(request, outcome="success")
        await commit_with_audit(session, request)
    return (
        LOGIN_PAGE
        .replace("__AUTH_STYLE__", _AUTH_PAGE_STYLE)
        .replace("{client_id}", _safe_template(client_id))
        .replace("{redirect_uri}", _safe_template(redirect_uri))
        .replace("{state}", _safe_template(state))
        .replace("{scope}", _safe_template(scope))
        .replace("{flow_token}", _safe_template(flow_token))
    )


@router.post("/authorize", dependencies=[Depends(oauth_authorize_post_limit)])
async def authorize_submit(
    request: Request,
    session: Session,
    email: str = Form(default=""),
    password: str = Form(default=""),
    client_id: str = Form(default=""),
    redirect_uri: str = Form(default=""),
    state: str = Form(default=""),
    scope: str = Form(default=SCOPE),
    consent: str = Form(default=""),
    flow_token: str = Form(default=""),
    classroom_ids: list[str] | None = Form(default=None),
) -> Response:
    audit_request(request, action="oauth.authorize", target_type="oauth_link", target_id="yandex")
    if not _redirect_allowed(redirect_uri):
        _authorize_failure(request, email, "invalid_redirect_uri")
        raise _client_error("invalid_redirect_uri")
    flow = await session.scalar(
        update(OAuthGrantORM)
        .where(
            OAuthGrantORM.token_hash == _hash(flow_token),
            OAuthGrantORM.kind == "flow",
            OAuthGrantORM.consumed.is_(False),
            OAuthGrantORM.revoked.is_(False),
            OAuthGrantORM.expires_at > _now(),
            OAuthGrantORM.client_id == client_id,
            OAuthGrantORM.redirect_uri == redirect_uri,
            OAuthGrantORM.state == state,
            OAuthGrantORM.scope == scope,
        )
        .values(consumed=True)
        .returning(OAuthGrantORM)
        .execution_options(synchronize_session=False, populate_existing=True)
    )
    if not flow:
        _authorize_failure(request, email, "invalid_request")
        raise _client_error("invalid_request")
    if not settings.YANDEX_CLIENT_ID or not hmac.compare_digest(client_id, settings.YANDEX_CLIENT_ID):
        _authorize_failure(request, email, "invalid_client")
        raise _client_error("invalid_client", 401)
    if scope != SCOPE:
        _authorize_failure(request, email, "unsupported_scope")
        await commit_with_audit(session, request, status_code=302)
        return RedirectResponse(
            _with_query(redirect_uri, {"error": "unsupported_scope", "state": state}),
            status_code=302,
        )

    # Учётная запись из БД (создана через админку): привязка разрешена,
    # только если включён доступ к Алисе. Если записи нет — fallback на
    # общую пару из настроек окружения (bootstrap/демо-режим).
    account = await find_account(session, email)
    if account is not None:
        credentials_valid = bool(
            account.active
            and account.yandex_enabled
            and verify_password(password, account.password_hash)
        )
        linked_user_id = account.email
    else:
        credentials_valid = bool(
            settings.YANDEX_DEMO_EMAIL
            and settings.YANDEX_DEMO_PASSWORD
            and hmac.compare_digest(
                email.strip().casefold(), settings.YANDEX_DEMO_EMAIL.strip().casefold()
            )
            and hmac.compare_digest(password, settings.YANDEX_DEMO_PASSWORD)
        )
        linked_user_id = email.strip().casefold()
    if not credentials_valid or consent.lower() not in {"true", "on", "1"}:
        _authorize_failure(request, email, "access_denied")
        await commit_with_audit(session, request, status_code=302)
        return RedirectResponse(
            _with_query(redirect_uri, {"error": "access_denied", "state": state}),
            status_code=302,
        )

    set_actor(
        request, actor_type="yandex", actor_id=linked_user_id,
        actor_name=(account.display_name if account else "") or linked_user_id,
        actor_role="voice",
    )
    from app.security.classroom_access import yandex_classroom_ids
    allowed = await yandex_classroom_ids(linked_user_id, session)
    if not allowed:
        _authorize_failure(request, email, "access_denied")
        await commit_with_audit(session, request, status_code=302)
        return RedirectResponse(_with_query(redirect_uri, {"error": "access_denied", "state": state}), status_code=302)
    if classroom_ids is None and len(allowed) > 1:
        consent_token = secrets.token_urlsafe(32)
        session.add(OAuthGrantORM(
            token_hash=_hash(consent_token), kind="consent", family_id=str(uuid4()),
            client_id=client_id, user_id=linked_user_id, redirect_uri=redirect_uri,
            state=state, scope=scope, classroom_ids=allowed,
            expires_at=_now() + timedelta(minutes=5), revoked=False, consumed=False, created_at=_now(),
        ))
        audit_request(request, action="oauth.selection_opened", target_id=linked_user_id)
        await commit_with_audit(session, request)
        return HTMLResponse(_selection_page(consent_token, allowed))
    selected = classroom_ids if classroom_ids is not None else allowed
    if not selected or len(selected) != len(set(selected)) or not set(selected).issubset(allowed):
        audit_request(request, outcome="failure", error_code="access_denied")
        await commit_with_audit(session, request, status_code=403)
        raise _client_error("access_denied", 403)
    return await _authorization_redirect(request, session, flow, linked_user_id, selected)


def _selection_page(consent_token: str, classroom_ids: list[str]) -> str:
    from app.deps import classrooms

    choices = "".join(
        '<label class="option">'
        f'<input type="checkbox" name="classroom_ids" value="{_safe_template(item)}">'
        f'<span>{_safe_template(classrooms[item].name if item in classrooms else item)}</span>'
        '</label>'
        for item in classroom_ids
    )
    return (
        '<!DOCTYPE html><html lang="ru"><head>'
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Аудитории для Алисы</title>'
        f'<style>{_AUTH_PAGE_STYLE}</style>'
        '</head><body>'
        '<main class="card wide">'
        '<div class="brand"><span class="brand-mark">✦</span> Умная аудитория</div>'
        '<h1>Выберите аудитории для Алисы</h1>'
        '<p class="lead">Можно выбрать одну или несколько аудиторий. '
        'Алиса будет управлять только отмеченными.</p>'
        '<form method="post" action="/oauth/authorize/consent">'
        f'<input type="hidden" name="consent_token" value="{_safe_template(consent_token)}">'
        f'<div class="options">{choices}</div>'
        '<label class="consent"><input type="checkbox" name="consent" value="true" required>'
        '<span>Разрешаю Алисе управлять выбранными аудиториями</span></label>'
        '<button type="submit">Подключить</button>'
        '</form>'
        '<p class="note">Выбранные аудитории сохранятся в привязке. '
        'Чтобы изменить набор, потребуется повторное подключение.</p>'
        '</main></body></html>'
    )


@router.post("/authorize/consent", dependencies=[Depends(oauth_authorize_post_limit)])
async def authorize_consent(
    request: Request, session: Session,
    consent_token: str = Form(default=""),
    classroom_ids: list[str] = Form(default=[]),
    consent: str = Form(default=""),
) -> RedirectResponse:
    from app.security.classroom_access import yandex_classroom_ids

    audit_request(request, action="oauth.authorize", target_type="oauth_link", target_id="yandex")
    source = await session.scalar(
        update(OAuthGrantORM).where(
            OAuthGrantORM.token_hash == _hash(consent_token), OAuthGrantORM.kind == "consent",
            OAuthGrantORM.consumed.is_(False), OAuthGrantORM.revoked.is_(False),
            OAuthGrantORM.expires_at > _now(),
        ).values(consumed=True).returning(OAuthGrantORM)
        .execution_options(synchronize_session=False, populate_existing=True)
    )
    if source is None or not _redirect_allowed(source.redirect_uri) or source.client_id != settings.YANDEX_CLIENT_ID:
        raise _client_error("invalid_request")
    allowed = set(await yandex_classroom_ids(source.user_id, session)) & set(source.classroom_ids or [])
    if (consent.lower() not in {"true", "on", "1"} or not classroom_ids
            or len(classroom_ids) != len(set(classroom_ids)) or not set(classroom_ids).issubset(allowed)):
        audit_request(request, outcome="failure", error_code="access_denied")
        await commit_with_audit(session, request, status_code=403)
        raise _client_error("access_denied", 403)
    set_actor(request, actor_type="yandex", actor_id=source.user_id,
              actor_name=source.user_id, actor_role="voice")
    return await _authorization_redirect(request, session, source, source.user_id, classroom_ids)


async def _authorization_redirect(
    request: Request, session: AsyncSession, source: OAuthGrantORM,
    linked_user_id: str, classroom_ids: list[str],
) -> RedirectResponse:
    code = secrets.token_urlsafe(32)
    now = _now()
    session.add(
        OAuthGrantORM(
            token_hash=_hash(code),
            kind="code",
            family_id=str(uuid4()),
            client_id=source.client_id,
            user_id=linked_user_id,
            redirect_uri=source.redirect_uri,
            state=source.state,
            scope=source.scope,
            classroom_ids=list(classroom_ids),
            expires_at=now + timedelta(seconds=AUTH_CODE_TTL_SECONDS),
            revoked=False,
            consumed=False,
            created_at=now,
        )
    )
    audit_request(request, target_id=linked_user_id, outcome="success", consent_granted=True,
                  classroom_ids=classroom_ids)
    await commit_with_audit(session, request, status_code=302)
    return RedirectResponse(
        _with_query(
            source.redirect_uri,
            {"code": code, "state": source.state, "client_id": source.client_id, "scope": source.scope},
        ),
        status_code=302,
    )


def _authorize_failure(request: Request, email: str, error_code: str) -> None:
    audit_request(
        request, outcome="failure", error_code=error_code,
        attempted_email=email.strip().casefold(),
    )


@router.post("/token", dependencies=[Depends(oauth_token_limit)])
async def token(
    request: Request,
    session: Session,
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, object]:
    audit_request(request, action="oauth.token", target_type="oauth_link", target_id="yandex")
    try:
        if "application/json" in request.headers.get("content-type", ""):
            body = TokenRequest.model_validate(await request.json())
        else:
            form = await request.form()
            body = TokenRequest.model_validate({key: str(value) for key, value in form.items()})
    except (ValidationError, ValueError):
        audit_request(request, outcome="failure", error_code="invalid_request")
        raise _client_error("invalid_request") from None
    grant_type = body.grant_type
    audit_request(
        request, grant_type=grant_type if grant_type in {"authorization_code", "refresh_token"} else "unsupported",
    )
    client_id = body.client_id
    client_secret = body.client_secret
    basic_credentials = _basic_client_credentials(authorization)
    if basic_credentials:
        client_id, client_secret = basic_credentials
    if not _configured_client(client_id, client_secret):
        audit_request(request, outcome="failure", error_code="invalid_client")
        raise _client_error("invalid_client", 401)

    if grant_type == "authorization_code":
        code = body.code or ""
        redirect_uri = body.redirect_uri or ""
        grant = await session.scalar(
            update(OAuthGrantORM)
            .where(
                OAuthGrantORM.token_hash == _hash(code),
                OAuthGrantORM.kind == "code",
                OAuthGrantORM.revoked.is_(False),
                OAuthGrantORM.consumed.is_(False),
                OAuthGrantORM.expires_at > _now(),
                OAuthGrantORM.client_id == client_id,
                OAuthGrantORM.redirect_uri == redirect_uri,
                OAuthGrantORM.scope == SCOPE,
            )
            .values(consumed=True)
            .returning(OAuthGrantORM)
            .execution_options(synchronize_session=False, populate_existing=True)
        )
        if not grant:
            audit_request(request, outcome="failure", error_code="invalid_grant")
            raise _client_error("invalid_grant")
        set_actor(
            request, actor_type="yandex", actor_id=grant.user_id,
            actor_name=grant.user_id, actor_role="voice",
        )
        access, refresh = await _issue_tokens(session, grant)
        audit_request(request, target_id=grant.user_id, outcome="success")
        await commit_with_audit(session, request)
        return _token_response(access, refresh, grant.scope)

    if grant_type == "refresh_token":
        presented = body.refresh_token or ""
        grant = await session.scalar(
            select(OAuthGrantORM).where(OAuthGrantORM.token_hash == _hash(presented))
        )
        if not grant or grant.kind != "refresh" or grant.client_id != client_id or grant.scope != SCOPE:
            audit_request(request, outcome="failure", error_code="invalid_grant")
            raise _client_error("invalid_grant")
        claimed = await session.scalar(
            update(OAuthGrantORM)
            .where(
                OAuthGrantORM.token_hash == _hash(presented),
                OAuthGrantORM.kind == "refresh",
                OAuthGrantORM.client_id == client_id,
                OAuthGrantORM.scope == SCOPE,
                OAuthGrantORM.consumed.is_(False),
                OAuthGrantORM.revoked.is_(False),
                OAuthGrantORM.expires_at > _now(),
            )
            .values(consumed=True)
            .returning(OAuthGrantORM)
            .execution_options(synchronize_session=False, populate_existing=True)
        )
        if not claimed:
            audit_request(request, outcome="failure", error_code="invalid_grant")
            if grant.consumed:
                await session.execute(
                    update(OAuthGrantORM)
                    .where(OAuthGrantORM.family_id == grant.family_id)
                    .values(revoked=True)
                )
                audit_request(
                    request, target_id=grant.user_id, refresh_reuse_detected=True,
                    family_revoked=True,
                )
                await commit_with_audit(session, request, status_code=400)
            raise _client_error("invalid_grant")
        set_actor(
            request, actor_type="yandex", actor_id=claimed.user_id,
            actor_name=claimed.user_id, actor_role="voice",
        )
        access, refresh = await _issue_tokens(session, claimed)
        audit_request(request, target_id=claimed.user_id, outcome="success")
        await commit_with_audit(session, request)
        return _token_response(access, refresh, grant.scope)

    audit_request(request, outcome="failure", error_code="unsupported_grant_type")
    raise _client_error("unsupported_grant_type")


async def _issue_tokens(
    session: AsyncSession, source: OAuthGrantORM
) -> tuple[str, str]:
    now = _now()
    access, refresh = secrets.token_urlsafe(48), secrets.token_urlsafe(48)
    session.add_all(
        [
            OAuthGrantORM(
                token_hash=_hash(access), kind="access", family_id=source.family_id,
                client_id=source.client_id, user_id=source.user_id, redirect_uri="",
                scope=source.scope, expires_at=now + timedelta(seconds=ACCESS_TTL_SECONDS),
                classroom_ids=source.classroom_ids,
                revoked=False, consumed=False, created_at=now,
            ),
            OAuthGrantORM(
                token_hash=_hash(refresh), kind="refresh", family_id=source.family_id,
                client_id=source.client_id, user_id=source.user_id, redirect_uri="",
                scope=source.scope, expires_at=now + timedelta(days=30),
                classroom_ids=source.classroom_ids,
                revoked=False, consumed=False, created_at=now,
            ),
        ]
    )
    return access, refresh


def _token_response(access: str, refresh: str, scope: str) -> dict[str, object]:
    return {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": ACCESS_TTL_SECONDS,
        "refresh_token": refresh,
        "scope": scope,
    }


async def authenticate_access_token(
    session: AsyncSession, authorization: str | None
) -> OAuthGrantORM:
    scheme, _, token_value = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token_value or len(token_value) > 2048:
        raise _client_error("invalid_token", 401)
    grant = await session.scalar(
        select(OAuthGrantORM).where(OAuthGrantORM.token_hash == _hash(token_value))
    )
    if (
        not grant
        or grant.kind != "access"
        or grant.scope != SCOPE
        or grant.revoked
        or _as_utc(grant.expires_at) <= _now()
    ):
        raise _client_error("invalid_token", 401)
    account = await find_account(session, grant.user_id)
    if account is not None and (not account.active or not account.yandex_enabled):
        raise _client_error("invalid_token", 401)
    if account is None and grant.user_id != settings.YANDEX_DEMO_EMAIL.strip().casefold():
        raise _client_error("invalid_token", 401)
    return grant


@router.post("/revoke", dependencies=[Depends(oauth_revoke_limit)])
async def revoke(
    request: Request,
    session: Session,
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, bool]:
    audit_request(request, action="oauth.revoke", target_type="oauth_link", target_id="yandex")
    try:
        if "application/json" in request.headers.get("content-type", ""):
            fields = RevokeRequest.model_validate(await request.json()).model_dump()
        else:
            fields = {key: str(value) for key, value in (await request.form()).items()}
    except (ValidationError, ValueError):
        audit_request(request, outcome="failure", error_code="invalid_request")
        raise _client_error("invalid_request") from None
    token = fields.get("token", "")
    client_id = fields.get("client_id")
    client_secret = fields.get("client_secret")
    basic_credentials = _basic_client_credentials(authorization)
    if basic_credentials:
        client_id, client_secret = basic_credentials
    if not _configured_client(client_id, client_secret):
        audit_request(request, outcome="failure", error_code="invalid_client")
        raise _client_error("invalid_client", 401)
    if token and len(token) <= 2048:
        grant = await session.scalar(
            select(OAuthGrantORM).where(OAuthGrantORM.token_hash == _hash(token))
        )
        if grant and grant.client_id == client_id and grant.kind in {"access", "refresh"} and grant.scope == SCOPE:
            if not grant.consumed and not grant.revoked and _as_utc(grant.expires_at) > _now():
                set_actor(
                    request, actor_type="yandex", actor_id=grant.user_id,
                    actor_name=grant.user_id, actor_role="voice",
                )
            await session.execute(
                update(OAuthGrantORM)
                .where(OAuthGrantORM.family_id == grant.family_id)
                .values(revoked=True)
            )
            audit_request(
                request, target_id=grant.user_id, outcome="success", family_revoked=True,
            )
            await commit_with_audit(session, request)
            return {"revoked": True}
    audit_request(request, outcome="success", family_revoked=False)
    return {"revoked": True}
