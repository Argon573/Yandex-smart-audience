"""Backend-страница админки: учётные записи и журнал аудита без фронтенда.

Статический HTML + fetch к защищённым /api/v1/admin/*: без валидного токена
роль admin данные недоступны, поэтому страница без входа ничего не показывает.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["admin-page"])

ADMIN_PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Админка — Умная аудитория</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; margin: 0; padding: 24px; line-height: 1.45; }
  h1 { font-size: 22px; margin: 0 0 4px; }
  h2 { font-size: 16px; margin: 24px 0 8px; }
  .muted { opacity: .7; font-size: 13px; }
  .card { border: 1px solid rgba(128,128,128,.35); border-radius: 10px; padding: 16px; max-width: 980px; }
  form.login { max-width: 340px; display: grid; gap: 10px; }
  label { display: grid; gap: 4px; font-size: 13px; }
  input[type=text], input[type=email], input[type=password], input[type=datetime-local], select {
    padding: 8px 10px; border: 1px solid rgba(128,128,128,.5); border-radius: 6px; font-size: 14px;
    background: transparent; color: inherit;
  }
  button { padding: 8px 14px; border-radius: 6px; border: 1px solid rgba(128,128,128,.5);
           background: rgba(128,128,128,.15); color: inherit; cursor: pointer; font-size: 14px; }
  button:hover { background: rgba(128,128,128,.3); }
  button.danger { border-color: #c0392b; color: #c0392b; }
  button.small { padding: 4px 8px; font-size: 12px; }
  table { border-collapse: collapse; width: 100%; font-size: 14px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid rgba(128,128,128,.3); vertical-align: top; }
  th { font-size: 12px; text-transform: uppercase; letter-spacing: .04em; opacity: .7; }
  .row-actions { display: flex; flex-wrap: wrap; gap: 6px; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px;
           border: 1px solid rgba(128,128,128,.5); }
  .badge.on { border-color: #2e8b57; color: #2e8b57; }
  .badge.off { opacity: .6; }
  .badge.failure { border-color: #c0392b; color: #c0392b; }
  .notice { border-radius: 8px; padding: 12px 14px; margin: 12px 0; font-size: 14px;
            border: 1px solid rgba(128,128,128,.4); }
  .notice.secret { border-color: #2e8b57; }
  .notice.error { border-color: #c0392b; color: #c0392b; }
  .notice code { font-size: 16px; font-weight: 600; letter-spacing: .06em; }
  .create-grid { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; }
  .create-grid label { min-width: 180px; }
  .checkbox { display: flex; align-items: center; gap: 6px; font-size: 14px; }
  .classroom-fieldset { border: 1px solid rgba(128,128,128,.35); border-radius: 6px; padding: 10px; margin: 0; min-width: 0; }
  .create-grid > .classroom-fieldset { flex-basis: 100%; }
  .classroom-options { display: flex; flex-wrap: wrap; gap: 8px 16px; }
  .classroom-options label { min-width: 0; }
  .classroom-hint { margin-top: 6px; }
  .classroom-editor { min-width: 180px; }
  .classroom-editor summary { cursor: pointer; }
  .classroom-editor summary .muted { display: block; }
  .classroom-editor .classroom-fieldset { margin: 8px 0; }
  .users-scroll { overflow-x: auto; }
  .users-table { min-width: 900px; }
  .hidden { display: none; }
  header.bar { display: flex; justify-content: space-between; align-items: center; max-width: 980px; }
  button:disabled { cursor: default; opacity: .5; }
  .audit-heading, .audit-pagination { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; }
  .audit-heading h2 { margin: 0; }
  .audit-filters { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; margin: 12px 0; }
  .audit-filters input, .audit-filters select { min-width: 0; }
  .audit-filter-actions { display: flex; gap: 8px; align-items: end; }
  .audit-scroll { overflow-x: auto; }
  .audit-table { min-width: 1000px; font-size: 12px; }
  .audit-table td { overflow-wrap: anywhere; }
  .audit-table .muted { font-size: 12px; }
  .audit-table time { white-space: nowrap; }
  .audit-table td:nth-child(3) code { white-space: nowrap; }
  .audit-table summary { cursor: pointer; }
  .audit-table pre { max-width: 420px; max-height: 280px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; margin: 8px 0 0; font-size: 12px; }
  .audit-pagination { margin-top: 12px; }
</style>
</head>
<body>
<header class="bar">
  <div>
    <h1>Админка — Умная аудитория</h1>
    <div class="muted">Учётные записи для входа в панель и для привязки навыка к Алисе</div>
  </div>
  <button id="logout" class="hidden" type="button">Выйти</button>
</header>

<section id="login-view" class="card" style="margin-top:16px">
  <form class="login" id="login-form">
    <div class="muted">Вход только для администратора (bootstrap-аккаунт из настроек сервера).</div>
    <label>Email <input type="email" id="login-email" autocomplete="username" required></label>
    <label>Пароль <input type="password" id="login-password" autocomplete="current-password" required></label>
    <button type="submit">Войти</button>
  </form>
</section>

<section id="panel-view" class="hidden" style="margin-top:16px">
  <div id="notice"></div>

  <div class="card" style="margin-bottom:16px">
    <h2 style="margin-top:0">Новая аудитория</h2>
    <form class="create-grid" id="classroom-create-form">
      <label>Название <input type="text" id="classroom-new-name" maxlength="80" required placeholder="Аудитория 303"></label>
      <button id="classroom-create-button" type="submit">Создать аудиторию</button>
    </form>
    <div class="muted" style="margin-top:8px">
      Новая аудитория получит отдельный симулятор с тем же набором приборов.
      Доступы преподавателям и операторам выдаются в таблице ниже.
    </div>
  </div>

  <div class="card">
    <h2 style="margin-top:0">Новая учётная запись</h2>
    <form class="create-grid" id="create-form">
      <label>Email <input type="email" id="new-email" required placeholder="teacher@example.com"></label>
      <label>Имя <input type="text" id="new-name" placeholder="Иванова М.С."></label>
      <label>Роль в панели
        <select id="new-role">
          <option value="teacher">teacher</option>
          <option value="operator">operator</option>
          <option value="admin">admin</option>
        </select>
      </label>
      <label class="checkbox"><input type="checkbox" id="new-yandex"> Доступ к Алисе (OAuth)</label>
      <fieldset id="new-classrooms" class="classroom-fieldset" disabled aria-describedby="new-classroom-hint">
        <legend>Доступ к аудиториям</legend>
        <div id="new-classroom-options" class="classroom-options"></div>
      </fieldset>
      <div id="new-classroom-hint" class="muted" role="status">Загрузка аудиторий…</div>
      <button id="create-user" type="submit" disabled>Создать</button>
    </form>
    <div class="muted" style="margin-top:8px">
      Временный пароль показывается один раз при создании. Публичной регистрации нет.
    </div>
  </div>

  <h2>Учётные записи <button id="users-refresh" class="small" type="button">Обновить</button></h2>
  <div class="card users-scroll" style="padding:0">
    <table class="users-table">
      <thead>
        <tr>
          <th>Email</th><th>Имя</th><th>Роль</th><th>Аудитории</th><th>Алиса</th><th>Статус</th><th>Действия</th>
        </tr>
      </thead>
      <tbody id="users-body">
        <tr><td colspan="7" class="muted">Загрузка…</td></tr>
      </tbody>
    </table>
  </div>

  <section id="audit-view" class="card hidden" style="margin-top:24px" aria-labelledby="audit-heading">
    <div class="audit-heading">
      <h2 id="audit-heading">Журнал аудита</h2>
      <button id="audit-refresh" type="button">Обновить</button>
    </div>
    <p class="muted">Входы, создание учётных записей и другие действия. Время и даты фильтров — в вашем часовом поясе. «Обновить» загружает новые события с первой страницы.</p>
    <form id="audit-filters" class="audit-filters">
      <label>Кто (точный ID или email)
        <input id="audit-actor" type="text" placeholder="admin@example.com">
      </label>
      <label>Действие (точное имя)
        <input id="audit-action" type="text" list="audit-actions" placeholder="user.created">
      </label>
      <label>Объект (точный ID)
        <input id="audit-target" type="text" placeholder="ID объекта">
      </label>
      <label>Результат
        <select id="audit-outcome">
          <option value="">Все</option>
          <option value="success">Успех</option>
          <option value="failure">Ошибка</option>
        </select>
      </label>
      <label>С <input id="audit-since" type="datetime-local" step="1"></label>
      <label>По <input id="audit-until" type="datetime-local" step="1"></label>
      <div class="audit-filter-actions">
        <button type="submit">Найти</button>
        <button id="audit-clear" type="button">Сбросить</button>
      </div>
    </form>
    <datalist id="audit-actions">
      <option value="classroom.created"></option>
      <option value="user.created"></option><option value="user.updated"></option>
      <option value="user.deleted"></option><option value="user.password_reset"></option>
      <option value="auth.login"></option><option value="auth.logout"></option>
      <option value="auth.refresh"></option><option value="device.command"></option>
      <option value="mode.preview"></option><option value="run.created"></option>
      <option value="run.finished"></option><option value="run.step"></option>
      <option value="http.request"></option>
    </datalist>
    <div id="audit-status" class="muted" role="status" aria-live="polite"></div>
    <div class="audit-scroll">
      <table id="audit-table" class="audit-table" aria-label="События журнала аудита" aria-busy="false">
        <thead>
          <tr><th>Время</th><th>Кто</th><th>Действие</th><th>Объект</th><th>Результат</th><th>Запрос</th><th>Подробности</th></tr>
        </thead>
        <tbody id="audit-body"></tbody>
      </table>
    </div>
    <div class="audit-pagination">
      <span id="audit-total" class="muted">Всего: —</span>
      <div class="row-actions">
        <button id="audit-previous" type="button" disabled>Назад</button>
        <button id="audit-next" type="button" disabled>Далее</button>
      </div>
    </div>
  </section>
</section>

<script>
(function () {
  const ACCESS_KEY = 'smart-admin-access';
  const REFRESH_KEY = 'smart-admin-refresh';
  const loginView = document.getElementById('login-view');
  const panelView = document.getElementById('panel-view');
  const logoutButton = document.getElementById('logout');
  const notice = document.getElementById('notice');
  const usersBody = document.getElementById('users-body');
  const usersRefresh = document.getElementById('users-refresh');
  const newRole = document.getElementById('new-role');
  const newClassrooms = document.getElementById('new-classrooms');
  const newClassroomOptions = document.getElementById('new-classroom-options');
  const newClassroomHint = document.getElementById('new-classroom-hint');
  const createButton = document.getElementById('create-user');
  const classroomCreateForm = document.getElementById('classroom-create-form');
  const classroomNewName = document.getElementById('classroom-new-name');
  const classroomCreateButton = document.getElementById('classroom-create-button');
  let classroomCatalog = [];
  let classroomsReady = false;
  let classroomError = '';
  let creatingUser = false;
  let creatingClassroom = false;
  let usersRequestVersion = 0;
  const auditView = document.getElementById('audit-view');
  const auditForm = document.getElementById('audit-filters');
  const auditBody = document.getElementById('audit-body');
  const auditTable = document.getElementById('audit-table');
  const auditStatus = document.getElementById('audit-status');
  const auditTotalLabel = document.getElementById('audit-total');
  const auditRefresh = document.getElementById('audit-refresh');
  const auditPrevious = document.getElementById('audit-previous');
  const auditNext = document.getElementById('audit-next');
  const AUDIT_LIMIT = 50;
  let auditFilters = {};
  let auditSnapshotUntil = null;
  let auditOffset = 0;
  let auditTotal = null;
  let auditLoading = false;
  let auditRequestVersion = 0;

  function token() { return sessionStorage.getItem(ACCESS_KEY); }

  function showLogin(message) {
    sessionStorage.removeItem(ACCESS_KEY);
    sessionStorage.removeItem(REFRESH_KEY);
    panelView.classList.add('hidden');
    loginView.classList.remove('hidden');
    logoutButton.classList.add('hidden');
    usersRequestVersion += 1;
    classroomsReady = false;
    classroomCatalog = [];
    classroomError = '';
    usersBody.innerHTML = '';
    newClassroomOptions.innerHTML = '';
    classroomCreateForm.reset();
    creatingClassroom = false;
    classroomCreateButton.disabled = false;
    updateClassroomControls();
    clearAudit();
    if (message) renderNotice(message, 'error');
  }

  function showPanel() {
    loginView.classList.add('hidden');
    panelView.classList.remove('hidden');
    logoutButton.classList.remove('hidden');
    auditView.classList.remove('hidden');
    loadUsers().then(function () { loadAudit(true); });
  }

  function renderNotice(html, kind) {
    notice.innerHTML = '';
    if (!html) return;
    const box = document.createElement('div');
    box.className = 'notice' + (kind ? ' ' + kind : '');
    box.innerHTML = html;
    notice.appendChild(box);
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, function (ch) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  }

  function selectedClassrooms(container) {
    return Array.from(container.querySelectorAll('input[name="classroom_ids"]:checked'), function (input) {
      return input.value;
    });
  }

  function classroomChoices(selected) {
    if (!classroomCatalog.length) return '<span class="muted">Аудитории не найдены.</span>';
    return classroomCatalog.map(function (room) {
      return '<label class="checkbox"><input type="checkbox" name="classroom_ids" value="' +
        escapeHtml(room.id) + '"' + (selected.includes(room.id) ? ' checked' : '') + '> ' +
        escapeHtml(room.name) + '</label>';
    }).join('');
  }

  function classroomSummary(ids) {
    return ids.map(function (id) {
      const room = classroomCatalog.find(function (item) { return item.id === id; });
      return room ? room.name : id;
    }).join(', ') || 'Нет доступа';
  }

  function updateClassroomControls() {
    const isAdmin = newRole.value === 'admin';
    newClassrooms.disabled = !classroomsReady || isAdmin || creatingUser;
    createButton.disabled = !classroomsReady || creatingUser;
    newClassroomHint.textContent = classroomError || (!classroomsReady ? 'Загрузка аудиторий…' :
      isAdmin ? 'Роль admin даёт доступ ко всем существующим аудиториям.' :
      'Выберите разрешённые аудитории. Без выбора у аккаунта не будет доступа к аудиториям.');
  }

  function classroomEditor(user) {
    if (user.panel_role === 'admin') {
      return '<span>Все аудитории</span><div class="muted">Доступ по роли admin</div>';
    }
    return '<details class="classroom-editor"><summary>' + escapeHtml(classroomSummary(user.classroom_ids || [])) +
      '<span class="muted">Изменить доступы</span></summary>' +
      '<fieldset class="classroom-fieldset"><legend>Доступ к аудиториям</legend>' +
      '<div class="classroom-options">' + classroomChoices(user.classroom_ids || []) + '</div></fieldset>' +
      '<div class="row-actions"><button class="small" data-action="classrooms" type="button">Сохранить доступы</button>' +
      '<button class="small" data-action="classrooms-cancel" type="button">Отмена</button></div>' +
      '<div class="muted classroom-hint">Без выбора — нет доступа к аудиториям.</div></details>';
  }

  async function refreshSession() {
    const refreshToken = sessionStorage.getItem(REFRESH_KEY);
    if (!refreshToken) return false;
    const response = await fetch('/api/v1/auth/refresh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });
    if (!response.ok) return false;
    const data = await response.json();
    sessionStorage.setItem(ACCESS_KEY, data.access_token);
    sessionStorage.setItem(REFRESH_KEY, data.refresh_token);
    return true;
  }

  async function api(path, options) {
    const requestOptions = Object.assign({}, options);
    requestOptions.headers = Object.assign({}, requestOptions.headers, {
      Authorization: 'Bearer ' + token(),
    });
    if (requestOptions.body && typeof requestOptions.body !== 'string') {
      requestOptions.headers['Content-Type'] = 'application/json';
      requestOptions.body = JSON.stringify(requestOptions.body);
    }
    let response = await fetch(path, requestOptions);
    if (response.status === 401 && (await refreshSession())) {
      requestOptions.headers.Authorization = 'Bearer ' + token();
      response = await fetch(path, requestOptions);
    }
    if (response.status === 401) {
      showLogin('Сессия истекла — войдите снова.');
      throw new Error('unauthorized');
    }
    if (response.status === 204) return null;
    const data = await response.json().catch(function () { return {}; });
    if (!response.ok) {
      const message = data.error && data.error.message
        ? data.error.message
        : 'Ошибка запроса (' + response.status + ')';
      throw new Error(message);
    }
    return data;
  }

  async function loadUsers() {
    const requestVersion = ++usersRequestVersion;
    classroomsReady = false;
    classroomError = '';
    usersRefresh.disabled = true;
    updateClassroomControls();
    try {
      const rooms = await api('/api/v1/classrooms?limit=200');
      const data = await api('/api/v1/admin/users?limit=200');
      if (requestVersion !== usersRequestVersion || !token()) return;
      classroomCatalog = rooms.items;
      newClassroomOptions.innerHTML = classroomChoices(selectedClassrooms(newClassroomOptions));
      classroomsReady = true;
      if (!data.items.length) {
        usersBody.innerHTML = '<tr><td colspan="7" class="muted">Учётных записей пока нет.</td></tr>';
        return;
      }
      usersBody.innerHTML = data.items.map(function (user) {
        const yandex = user.yandex_enabled
          ? '<span class="badge on">да</span>'
          : '<span class="badge off">нет</span>';
        const status = user.active
          ? '<span class="badge on">активен</span>'
          : '<span class="badge off">отключён</span>';
        return '<tr data-id="' + escapeHtml(user.id) + '" data-email="' + escapeHtml(user.email) +
          '" data-classroom-ids="' + escapeHtml(JSON.stringify(user.classroom_ids || [])) + '">' +
          '<td>' + escapeHtml(user.email) + '</td>' +
          '<td>' + escapeHtml(user.display_name || '—') + '</td>' +
          '<td>' + escapeHtml(user.panel_role) + '</td>' +
          '<td>' + classroomEditor(user) + '</td>' +
          '<td>' + yandex + '</td>' +
          '<td>' + status + '</td>' +
          '<td><div class="row-actions">' +
            '<button class="small" data-action="password" type="button">Сброс пароля</button>' +
            '<button class="small" data-action="yandex" type="button">' +
              (user.yandex_enabled ? 'Отключить Алису' : 'Разрешить Алису') + '</button>' +
            '<button class="small" data-action="active" type="button">' +
              (user.active ? 'Отключить' : 'Включить') + '</button>' +
            '<button class="small danger" data-action="delete" type="button">Удалить</button>' +
          '</div></td>' +
        '</tr>';
      }).join('');
    } catch (error) {
      if (requestVersion === usersRequestVersion && error.message !== 'unauthorized') {
        classroomError = 'Не удалось загрузить данные. Нажмите «Обновить»: ' + error.message;
        usersBody.innerHTML = '<tr><td colspan="7" class="muted">' +
          escapeHtml(error.message) + '</td></tr>';
      }
    } finally {
      if (requestVersion === usersRequestVersion) {
        usersRefresh.disabled = false;
        updateClassroomControls();
      }
    }
  }

  newRole.addEventListener('change', updateClassroomControls);
  usersRefresh.addEventListener('click', function () {
    loadUsers().then(function () { loadAudit(true); });
  });

  function updateAuditPagination() {
    auditTotalLabel.textContent = auditTotal === null ? 'Всего: —' : 'Всего: ' + auditTotal +
      (auditTotal ? ' · ' + (auditOffset + 1) + '–' + Math.min(auditOffset + AUDIT_LIMIT, auditTotal) : '');
    auditPrevious.disabled = auditLoading || auditOffset === 0;
    auditNext.disabled = auditLoading || auditTotal === null || auditOffset + AUDIT_LIMIT >= auditTotal;
    auditRefresh.disabled = auditLoading;
    auditTable.setAttribute('aria-busy', auditLoading ? 'true' : 'false');
  }

  function clearAudit() {
    auditRequestVersion += 1;
    auditView.classList.add('hidden');
    auditBody.innerHTML = '';
    auditStatus.textContent = '';
    auditStatus.className = 'muted';
    auditForm.reset();
    auditFilters = {};
    auditSnapshotUntil = null;
    auditOffset = 0;
    auditTotal = null;
    auditLoading = false;
    updateAuditPagination();
  }

  function renderAuditRows(items) {
    if (!items.length) {
      auditBody.innerHTML = '<tr><td colspan="7" class="muted">События по выбранным фильтрам не найдены.</td></tr>';
      return;
    }
    auditBody.innerHTML = items.map(function (item) {
      const actorTypes = { panel: 'Панель', yandex: 'Яндекс', anonymous: 'Аноним', system: 'Система' };
      const actor = item.actor_name || item.actor_id || actorTypes[item.actor_type] || item.actor_type || '—';
      const actorMeta = [item.actor_type, item.actor_role].filter(Boolean).join(' · ');
      const occurredAt = new Date(item.occurred_at);
      const time = Number.isNaN(occurredAt.getTime()) ? escapeHtml(item.occurred_at || '—') :
        '<time datetime="' + escapeHtml(item.occurred_at) + '" title="' + escapeHtml(item.occurred_at) + '">' +
        escapeHtml(occurredAt.toLocaleString('ru-RU')) + '</time>';
      const outcome = item.outcome === 'success' ? '<span class="badge on">Успех</span>' :
        item.outcome === 'failure' ? '<span class="badge failure">Ошибка</span>' : escapeHtml(item.outcome || '—');
      const request = [item.http_method, item.path].filter(Boolean).join(' ') || 'Данные запроса';
      const responseMeta = [
        item.status_code == null ? null : 'HTTP ' + item.status_code,
        item.duration_ms == null ? null : item.duration_ms + ' мс',
      ].filter(Boolean).join(' · ');
      return '<tr>' +
        '<td>' + time + '</td>' +
        '<td>' + escapeHtml(actor) + '<div class="muted">' + escapeHtml(actorMeta) + '</div>' +
          (item.actor_name && item.actor_id ? '<div class="muted">ID: ' + escapeHtml(item.actor_id) + '</div>' : '') + '</td>' +
        '<td><code>' + escapeHtml(item.action || '—') + '</code></td>' +
        '<td>' + escapeHtml(item.target_type || '—') +
          '<div class="muted">' + escapeHtml(item.target_id == null ? '—' : item.target_id) + '</div></td>' +
        '<td>' + outcome + '</td>' +
        '<td><details><summary><code>' + escapeHtml(request) + '</code></summary>' +
          '<div class="muted">' + escapeHtml(responseMeta) + '</div>' +
          '<div class="muted">ID запроса: ' + escapeHtml(item.request_id || '—') + '</div>' +
          '<div class="muted">IP: ' + escapeHtml(item.client_ip || '—') + '</div></details></td>' +
        '<td><details><summary>Данные</summary>' +
          '<div class="muted">ID события: ' + escapeHtml(item.id) + '</div>' +
          '<pre>' + escapeHtml(JSON.stringify(item.details || {}, null, 2)) + '</pre></details></td>' +
      '</tr>';
    }).join('');
  }

  async function loadAudit(resetOffset) {
    if (!token() || auditView.classList.contains('hidden')) return;
    if (resetOffset || !auditSnapshotUntil) {
      auditOffset = 0;
      const snapshotNow = Date.now();
      const requestedUntil = auditFilters.until ? Date.parse(auditFilters.until) : snapshotNow;
      auditSnapshotUntil = new Date(Math.min(requestedUntil, snapshotNow)).toISOString();
    }
    const requestVersion = ++auditRequestVersion;
    auditLoading = true;
    auditStatus.className = 'muted';
    auditStatus.textContent = 'Загрузка журнала…';
    auditBody.innerHTML = '<tr><td colspan="7" class="muted">Загрузка…</td></tr>';
    updateAuditPagination();
    const params = new URLSearchParams({ limit: String(AUDIT_LIMIT), offset: String(auditOffset) });
    Object.keys(auditFilters).forEach(function (key) { params.set(key, auditFilters[key]); });
    params.set('until', auditSnapshotUntil);
    try {
      const data = await api('/api/v1/admin/audit?' + params.toString());
      if (requestVersion !== auditRequestVersion || !token()) return;
      auditTotal = data.total;
      if (auditOffset > 0 && auditOffset >= auditTotal) {
        auditOffset = Math.max(0, Math.floor((auditTotal - 1) / AUDIT_LIMIT) * AUDIT_LIMIT);
        loadAudit();
        return;
      }
      renderAuditRows(data.items);
      auditStatus.textContent = data.items.length ? 'Загружено событий: ' + data.items.length + '.' : 'События не найдены.';
    } catch (error) {
      if (requestVersion !== auditRequestVersion || error.message === 'unauthorized') return;
      auditTotal = null;
      auditStatus.className = 'notice error';
      auditStatus.textContent = 'Не удалось загрузить журнал: ' + error.message;
      auditBody.innerHTML = '<tr><td colspan="7" class="muted">Журнал недоступен. Повторите запрос кнопкой «Обновить».</td></tr>';
    } finally {
      if (requestVersion === auditRequestVersion) {
        auditLoading = false;
        updateAuditPagination();
      }
    }
  }

  auditForm.addEventListener('submit', function (event) {
    event.preventDefault();
    const filters = {};
    ['actor', 'action', 'target', 'outcome'].forEach(function (key) {
      const value = document.getElementById('audit-' + key).value.trim();
      if (value) filters[key] = value;
    });
    for (const key of ['since', 'until']) {
      const value = document.getElementById('audit-' + key).value;
      if (!value) continue;
      const date = new Date(value);
      if (Number.isNaN(date.getTime())) {
        auditStatus.className = 'notice error';
        auditStatus.textContent = 'Укажите корректные дату и время.';
        return;
      }
      filters[key] = date.toISOString();
    }
    if (filters.since && filters.until && filters.since > filters.until) {
      auditStatus.className = 'notice error';
      auditStatus.textContent = 'Дата «С» не должна быть позже даты «По».';
      return;
    }
    auditFilters = filters;
    loadAudit(true);
  });

  document.getElementById('audit-clear').addEventListener('click', function () {
    auditForm.reset();
    auditFilters = {};
    loadAudit(true);
  });
  auditRefresh.addEventListener('click', function () { loadAudit(true); });
  auditPrevious.addEventListener('click', function () {
    if (auditPrevious.disabled) return;
    auditOffset = Math.max(0, auditOffset - AUDIT_LIMIT);
    loadAudit();
  });
  auditNext.addEventListener('click', function () {
    if (auditNext.disabled) return;
    auditOffset += AUDIT_LIMIT;
    loadAudit();
  });

  document.getElementById('login-form').addEventListener('submit', async function (event) {
    event.preventDefault();
    try {
      const response = await fetch('/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email: document.getElementById('login-email').value,
          password: document.getElementById('login-password').value,
        }),
      });
      const data = await response.json().catch(function () { return {}; });
      if (!response.ok) {
        const message = data.error && data.error.message ? data.error.message : 'Неверный email или пароль.';
        renderNotice(escapeHtml(message), 'error');
        return;
      }
      if (data.user && data.user.role !== 'admin') {
        renderNotice('Для админки нужна роль admin. Учётная запись: ' +
          escapeHtml(data.user.role) + '.', 'error');
        return;
      }
      sessionStorage.setItem(ACCESS_KEY, data.access_token);
      sessionStorage.setItem(REFRESH_KEY, data.refresh_token);
      renderNotice('');
      showPanel();
    } catch (error) {
      renderNotice('Не удалось войти: ' + escapeHtml(error.message), 'error');
    }
  });

  classroomCreateForm.addEventListener('submit', async function (event) {
    event.preventDefault();
    if (creatingClassroom) return;
    const name = classroomNewName.value.trim();
    if (name.length < 2) {
      renderNotice('Укажите название аудитории (минимум 2 символа).', 'error');
      return;
    }
    creatingClassroom = true;
    classroomCreateButton.disabled = true;
    try {
      const created = await api('/api/v1/admin/classrooms', {
        method: 'POST',
        body: { name: name },
      });
      renderNotice(
        'Создана аудитория <b>' + escapeHtml(created.name) + '</b>. ID: <code>' +
        escapeHtml(created.id) + '</code>. Доступы можно выдать в таблице ниже.',
        'secret'
      );
      classroomCreateForm.reset();
      await loadUsers();
      loadAudit(true);
    } catch (error) {
      if (error.message !== 'unauthorized') {
        renderNotice(escapeHtml(error.message), 'error');
        loadAudit(true);
      }
    } finally {
      creatingClassroom = false;
      classroomCreateButton.disabled = false;
    }
  });

  document.getElementById('create-form').addEventListener('submit', async function (event) {
    event.preventDefault();
    if (!classroomsReady || creatingUser) return;
    creatingUser = true;
    updateClassroomControls();
    try {
      const created = await api('/api/v1/admin/users', {
        method: 'POST',
        body: {
          email: document.getElementById('new-email').value,
          display_name: document.getElementById('new-name').value,
          panel_role: document.getElementById('new-role').value,
          yandex_enabled: document.getElementById('new-yandex').checked,
          classroom_ids: newRole.value === 'admin' ? [] : selectedClassrooms(newClassroomOptions),
        },
      });
      renderNotice(
        'Создана запись <b>' + escapeHtml(created.email) + '</b>. Временный пароль (покажите один раз): ' +
        '<code>' + escapeHtml(created.temporary_password) + '</code>',
        'secret'
      );
      event.target.reset();
      newClassroomOptions.querySelectorAll('input[name="classroom_ids"]').forEach(function (input) {
        input.checked = false;
      });
      await loadUsers();
      loadAudit(true);
    } catch (error) {
      renderNotice(escapeHtml(error.message), 'error');
      if (error.message !== 'unauthorized') loadAudit(true);
    } finally {
      creatingUser = false;
      updateClassroomControls();
    }
  });

  usersBody.addEventListener('click', async function (event) {
    const button = event.target.closest('button[data-action]');
    if (!button) return;
    const row = button.closest('tr');
    const id = row.dataset.id;
    const email = row.dataset.email;
    const action = button.dataset.action;
    if (action === 'classrooms-cancel') {
      const saved = JSON.parse(row.dataset.classroomIds);
      row.querySelectorAll('input[name="classroom_ids"]').forEach(function (input) {
        input.checked = saved.includes(input.value);
      });
      row.querySelector('.classroom-editor').open = false;
      return;
    }
    if (action === 'classrooms' && !classroomsReady) return;
    button.disabled = true;
    try {
      if (action === 'classrooms') {
        const ids = selectedClassrooms(row);
        await api('/api/v1/admin/users/' + id, { method: 'PATCH', body: { classroom_ids: ids } });
        renderNotice('Доступы для <b>' + escapeHtml(email) + '</b> сохранены: ' +
          escapeHtml(classroomSummary(ids)) + '. Изменения действуют сразу.');
      } else if (action === 'password') {
        if (!window.confirm('Сбросить пароль для ' + email + '? Активные сессии будут закрыты.')) return;
        const result = await api('/api/v1/admin/users/' + id + '/password', { method: 'POST' });
        renderNotice(
          'Новый временный пароль для <b>' + escapeHtml(email) + '</b> (покажите один раз): ' +
          '<code>' + escapeHtml(result.temporary_password) + '</code>',
          'secret'
        );
      } else if (action === 'yandex') {
        const enable = button.textContent.indexOf('Разрешить') === 0;
        await api('/api/v1/admin/users/' + id, {
          method: 'PATCH',
          body: { yandex_enabled: enable },
        });
        renderNotice('Доступ к Алисе для <b>' + escapeHtml(email) + '</b>: ' +
          (enable ? 'разрешён' : 'отключён') + '.');
      } else if (action === 'active') {
        const enable = button.textContent.indexOf('Включить') === 0;
        if (!enable && !window.confirm('Отключить ' + email + '? Его сессии будут закрыты.')) return;
        await api('/api/v1/admin/users/' + id, { method: 'PATCH', body: { active: enable } });
        renderNotice('Запись <b>' + escapeHtml(email) + '</b>: ' + (enable ? 'включена' : 'отключена') + '.');
      } else if (action === 'delete') {
        if (!window.confirm('Удалить ' + email + ' безвозвратно?')) return;
        await api('/api/v1/admin/users/' + id, { method: 'DELETE' });
        renderNotice('Запись <b>' + escapeHtml(email) + '</b> удалена.');
      }
      await loadUsers();
      loadAudit(true);
    } catch (error) {
      if (error.message !== 'unauthorized') {
        renderNotice(escapeHtml(error.message), 'error');
        loadAudit(true);
      }
    } finally {
      button.disabled = false;
    }
  });

  logoutButton.addEventListener('click', async function () {
    clearAudit();
    try { await api('/api/v1/auth/logout', { method: 'POST' }); } catch (error) {}
    showLogin('');
  });

  if (token()) { showPanel(); } else { showLogin(''); }
})();
</script>
</body>
</html>
"""


@router.get("/admin", response_class=HTMLResponse, include_in_schema=False)
async def admin_page() -> str:
    """Страница админки. Данные отдаются только авторизованным admin-токеном."""
    return ADMIN_PAGE
