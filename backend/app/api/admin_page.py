"""Backend-страница админки: управление учётными записями без фронтенда.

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
  input[type=text], input[type=email], input[type=password], select {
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
  .notice { border-radius: 8px; padding: 12px 14px; margin: 12px 0; font-size: 14px;
            border: 1px solid rgba(128,128,128,.4); }
  .notice.secret { border-color: #2e8b57; }
  .notice.error { border-color: #c0392b; color: #c0392b; }
  .notice code { font-size: 16px; font-weight: 600; letter-spacing: .06em; }
  .create-grid { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; }
  .create-grid label { min-width: 180px; }
  .checkbox { display: flex; align-items: center; gap: 6px; font-size: 14px; }
  .hidden { display: none; }
  header.bar { display: flex; justify-content: space-between; align-items: center; max-width: 980px; }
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
      <button type="submit">Создать</button>
    </form>
    <div class="muted" style="margin-top:8px">
      Временный пароль показывается один раз при создании. Публичной регистрации нет.
    </div>
  </div>

  <h2>Учётные записи</h2>
  <div class="card" style="padding:0">
    <table>
      <thead>
        <tr>
          <th>Email</th><th>Имя</th><th>Роль</th><th>Алиса</th><th>Статус</th><th>Действия</th>
        </tr>
      </thead>
      <tbody id="users-body">
        <tr><td colspan="6" class="muted">Загрузка…</td></tr>
      </tbody>
    </table>
  </div>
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

  function token() { return sessionStorage.getItem(ACCESS_KEY); }

  function showLogin(message) {
    sessionStorage.removeItem(ACCESS_KEY);
    sessionStorage.removeItem(REFRESH_KEY);
    panelView.classList.add('hidden');
    loginView.classList.remove('hidden');
    logoutButton.classList.add('hidden');
    if (message) renderNotice(message, 'error');
  }

  function showPanel() {
    loginView.classList.add('hidden');
    panelView.classList.remove('hidden');
    logoutButton.classList.remove('hidden');
    loadUsers();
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
    try {
      const data = await api('/api/v1/admin/users?limit=200');
      if (!data.items.length) {
        usersBody.innerHTML = '<tr><td colspan="6" class="muted">Учётных записей пока нет.</td></tr>';
        return;
      }
      usersBody.innerHTML = data.items.map(function (user) {
        const yandex = user.yandex_enabled
          ? '<span class="badge on">да</span>'
          : '<span class="badge off">нет</span>';
        const status = user.active
          ? '<span class="badge on">активен</span>'
          : '<span class="badge off">отключён</span>';
        return '<tr data-id="' + escapeHtml(user.id) + '" data-email="' + escapeHtml(user.email) + '">' +
          '<td>' + escapeHtml(user.email) + '</td>' +
          '<td>' + escapeHtml(user.display_name || '—') + '</td>' +
          '<td>' + escapeHtml(user.panel_role) + '</td>' +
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
      if (error.message !== 'unauthorized') {
        usersBody.innerHTML = '<tr><td colspan="6" class="muted">' +
          escapeHtml(error.message) + '</td></tr>';
      }
    }
  }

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

  document.getElementById('create-form').addEventListener('submit', async function (event) {
    event.preventDefault();
    try {
      const created = await api('/api/v1/admin/users', {
        method: 'POST',
        body: {
          email: document.getElementById('new-email').value,
          display_name: document.getElementById('new-name').value,
          panel_role: document.getElementById('new-role').value,
          yandex_enabled: document.getElementById('new-yandex').checked,
        },
      });
      renderNotice(
        'Создана запись <b>' + escapeHtml(created.email) + '</b>. Временный пароль (покажите один раз): ' +
        '<code>' + escapeHtml(created.temporary_password) + '</code>',
        'secret'
      );
      event.target.reset();
      loadUsers();
    } catch (error) {
      renderNotice(escapeHtml(error.message), 'error');
    }
  });

  usersBody.addEventListener('click', async function (event) {
    const button = event.target.closest('button[data-action]');
    if (!button) return;
    const row = button.closest('tr');
    const id = row.dataset.id;
    const email = row.dataset.email;
    const action = button.dataset.action;
    try {
      if (action === 'password') {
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
      loadUsers();
    } catch (error) {
      if (error.message !== 'unauthorized') renderNotice(escapeHtml(error.message), 'error');
    }
  });

  logoutButton.addEventListener('click', async function () {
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
