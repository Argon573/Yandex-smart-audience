# Умная аудитория (Smart Classroom)

Монорепозиторий проекта "Умная аудитория".

- `backend/` — FastAPI + Pydantic v2 + SQLAlchemy async (SQLite/aiosqlite для MVP)
- `frontend/` — React (Vite), разрабатывается отдельной командой

Документация: `Техническая документация бэкенда 1–3` (Архитектура, API-контракты, Device Adapter).

## Структура backend (по Части 1 §3)

```
backend/
├── config/yandex_allowlist.yaml   # allowlist C-09, версия 2026-10-27
├── requirements.txt
├── Dockerfile
├── .env.example
└── app/
    ├── main.py                    # FastAPI, CORS, request-id, все роутеры
    ├── config.py                  # Settings (pydantic-settings) по §10.3
    ├── deps.py                    # composition root: независимые контексты аудиторий
    ├── api/                       # транспорт: control_plane, runs, auth,
    │                              # operator, assistant, admin, oauth, provider_api, errors
    ├── classroom_core/            # сущности + порты (ModeRepository, StateSnapshotPort)
    ├── mode_engine/               # models, catalog (§11), engine (preview/run), exceptions
    ├── device_adapter/            # контракт C-03: contract, dto, in_memory (+faults)
    ├── provider/                  # маппинг на формат Яндекса, allowlist
    ├── storage/                   # async engine/session (aiosqlite)
    └── observability/             # /healthz /readyz /metrics, X-Request-Id middleware
```

Правило зависимостей: `app/api → module → domain/ports → storage`. Домен не знает о FastAPI, БД и Яндексе.

## Запуск

```bash
cd backend
python3.11 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

uvicorn app.main:app --reload   # http://localhost:8000
pytest
```

### Доступ к панели и HTTPS

В `.env` задайте отдельные реквизиты панели `APP_DEMO_EMAIL` и
`APP_DEMO_PASSWORD`; `APP_DEMO_ROLE` принимает `teacher`, `operator` или
`admin`. Не используйте пароль Яндекс-клиента как пароль панели. Вход
выполняется через `/api/v1/auth/login`; все остальные `/api/v1/*` требуют
Bearer-токен. Операторские и административные маршруты дополнительно
проверяют роль. Веб-панель показывает форму входа и обновляет токен через
refresh-token rotation.

Для локального `APP_ENV=local` HTTP разрешён. В остальных средах HTTPS
включается автоматически: терминируйте TLS на reverse proxy и передавайте
запрос в Uvicorn так, чтобы доверенный proxy выставлял корректную схему
HTTPS. Для локальной отладки настройку можно явно отключить через
`ENFORCE_HTTPS=false`. `/docs`, ReDoc и OpenAPI отключены вне локальной и
тестовой среды.

Чувствительные OAuth/login маршруты ограничены по частоте запросов.
Ограничитель хранит счётчики в памяти процесса; при нескольких workers или
репликах production-развёртывание должно заменить его общим хранилищем
(например Redis), иначе каждый worker будет считать лимиты отдельно.

### Несколько аудиторий и доступы

Backend содержит две аудитории с одним шаблоном оборудования:

| Аудитория | ID |
|-----------|----|
| 301 | `9f1b6a2e-0000-4000-8000-000000000001` |
| 302 | `9f1b6a2e-0000-4000-8000-000000000002` |

Каталог задаётся в `app/classroom_core/catalog.py`. У каждой аудитории свои
адаптер, состояние D01–D12, faults, присутствие, движок, блокировка, журнал
запусков и виртуальные переключатели режимов. Запуски в разных аудиториях
могут выполняться одновременно. Сброс очищает только выбранную аудиторию;
постоянный аудит сохраняется. Состояние симулятора и переключателей остаётся
в памяти процесса, аккаунты, разрешения, OAuth-привязки и запуски — в БД.
Для этого этапа поддерживается один backend worker; распределённых блокировок нет.

`GET /api/v1/classrooms` возвращает только доступные текущему пользователю
аудитории, с `limit`/`offset`. Все маршруты с `{classroomId}` проверяют
существование и доступ: неизвестная аудитория → 404, недоступная → 403.
Просмотр запуска, его шагов и SSE также проверяет аудиторию; общий журнал
`GET /api/v1/runs` фильтруется по разрешениям **до** подсчёта и пагинации.
В строках журнала есть `classroom_id`; SSE повторно проверяет доступ перед
отправкой событий и heartbeat, закрывая поток после отзыва разрешений.

Администратор видит все аудитории. Для преподавателей и операторов список
назначается полем `classroom_ids` в `POST /api/v1/admin/users` и
`PATCH /api/v1/admin/users/{userId}`; пустой список означает отсутствие
доступа, новые аккаунты по умолчанию создаются без аудиторий. Например:

```json
{
  "classroom_ids": ["9f1b6a2e-0000-4000-8000-000000000002"],
  "yandex_enabled": true
}
```

В ответах admin API и `GET /api/v1/auth/me` возвращается `classroom_ids`.
Изменение разрешений действует на существующие сессии. Роль оператора
дополнительно обязательна для операторских действий. Bootstrap-аккаунт из
настроек с ролью teacher/operator сохраняет доступ к аудитории 301.
В `/admin` при создании аккаунта доступны чекбоксы существующих аудиторий.
В таблице пользователей столбец «Аудитории» показывает выданные доступы;
нажмите «Изменить доступы», отметьте нужные аудитории и нажмите
«Сохранить доступы». Снятие всех отметок отзывает доступ ко всем аудиториям,
«Отмена» восстанавливает сохранённый выбор. Для роли `admin` отображается
доступ ко всем аудиториям по роли. Создание новых аудиторий через админку
не предусмотрено. Выбор аудитории в основном React-интерфейсе ещё предстоит
подключить.

При первом запуске новой версии БД обновляется без удаления данных:
существующим аккаунтам сохраняется доступ только к прежней аудитории 301;
старые OAuth-привязки также ограничены ею. Новые аудитории автоматически
не добавляются к прежним разрешениям.

При подключении Алисы пользователь входит своей локальной учётной записью
с `yandex_enabled=true`. Если ему доступно несколько аудиторий, backend
показывает отдельную страницу выбора с подтверждением; пароль на неё не
переносится. `POST /oauth/authorize/consent` принимает одноразовый
`consent_token`, повторяемое поле `classroom_ids` и `consent=true`.
Список проверяется повторно в момент подтверждения; пустой, повторяющийся
или недоступный выбор отклоняется. Если доступна одна аудитория, достаточно
подтверждения на странице входа.

Выбранные аудитории сохраняются в OAuth-коде и в семействе access/refresh
токенов, не расширяются при refresh. Provider API на каждом запросе берёт
пересечение выбора и текущих прав аккаунта. Отзыв права сразу запрещает
команды по уже выданному токену; добавление права не расширяет прежнее
согласие. Отключение аккаунта, запрет Яндекса и удаление аккаунта отзывают
его коды, незавершённые подтверждения и токены. Демо-вход Яндекса из
настроек ограничен аудиторией 301.

Публичные ID старых устройств аудитории 301 сохранены (`D05`,
`MODE-lecture`). Для остальных используется `<classroomId>:<localDeviceId>`,
например `9f1b6a2e-0000-4000-8000-000000000002:D05`. Discovery возвращает
готовые ID; в query/action нужно передавать их без изменений. Данные
`custom_data` не дают разрешений и не меняют выбранную по ID аудиторию.

Новые явные операторские маршруты:

- `DELETE /api/v1/operator/classrooms/{classroomId}/simulator/faults/{faultId}`;
- `GET /api/v1/operator/classrooms/{classroomId}/summary`.

Старый `DELETE /api/v1/operator/simulator/faults/{faultId}` определяет
владельца fault и проверяет его аудиторию. Старые `/api/v1/room`,
`/api/v1/operator/summary`, `/api/v1/assistant/devices` и
`/api/v1/assistant/voice-commands` принимают `classroom_id` и по умолчанию
работают с аудиторией 301; права всё равно проверяются. Сводка и история
голосовых команд разделены по аудиториям. Статус и отзыв привязки Яндекса
для обычного пользователя относятся только к его аккаунту; глобальный
просмотр и отзыв доступны администратору. Отзыв отменяет также ещё не
обменянные OAuth-коды и незавершённый выбор аудиторий. Прежнее ограничение
роли operator/admin для отзыва через панель сохранено.

### Постоянный журнал аудита

Откройте `/admin` на адресе бэкенда, войдите под учётной записью с ролью
`admin` и найдите раздел **«Журнал аудита»**. Он показывает время, автора,
действие, объект, результат и подробности. Доступны фильтры по точному email/ID
автора, имени действия, ID объекта, результату и периоду, а также пагинация.
В интерфейсе время локальное; API возвращает время UTC.
При переходе между страницами сохраняется временная граница выборки;
кнопка «Обновить» загружает новые события с первой страницы.

Журнал хранится в таблице `audit_events` той же БД, что и аккаунты/запуски.
Таблица создаётся автоматически при следующем старте бэкенда. Удаление
аккаунта, сброс симулятора и перезапуск сервера не очищают аудит. Записываются
новые события после установки этой версии; прежние действия восстановить
задним числом нельзя.

- Входы, неудачные попытки, обновления и завершения сессий, повторное
  использование refresh-токена и связанные отказы доступа.
- Создание, изменение, отключение и удаление аккаунтов, сбросы паролей:
  кто выполнил операцию, над каким аккаунтом и какие поля изменились.
- Команды приборов из панели и Яндекса, preview режимов, запросы запусков,
  создание запуска, итог каждого шага (включая число попыток) и завершение.
  Авторы запусков и отказов симулятора берутся из действующей авторизации.
- Действия оператора: faults, присутствие, сброс; OAuth-привязка, обмен,
  обновление и отзыв доступа; запросы чтения API и их ошибки.

`actor_type=panel` означает пользователя панели; `yandex` — локальную учётную
запись, к которой привязан навык, **не установленную личность говорящего**.
Неудачный вход с паролем и повторное использование refresh-токена остаются
`anonymous`; указанный при входе email — только заявленное имя. Затронутый
аккаунт при обнаружении повторного refresh сохраняется как объект события.
Восстановление прерванного запуска записывается от
`system` с исходным инициатором в подробностях.

Программный просмотр: `GET /api/v1/admin/audit` (Bearer, только `admin`).
Параметры: `actor`, `action`, `target`, `outcome=success|failure`, `since`,
`until`, `limit` (1–200, по умолчанию 50), `offset`. Границы периода
включительные, ISO 8601; без часового пояса трактуются как UTC. Ответ:
`{items, total, limit, offset}`, новые события первыми. Примеры действий:
`user.created`, `auth.login`, `device.command`, `run.step`, `run.finished`.
Сам просмотр журнала также учитывается в аудите и появится в следующем запросе.

Тела запросов/ответов, пароли, токены, OAuth-коды и строки запроса URL
не записываются. Сохраняются только явно выбранные сведения о действиях,
снимки безопасных полей и шаблон маршрута; `X-Request-Id` служит корреляцией,
а не доказательством личности. Технические `/healthz`, `/readyz`, `/metrics`,
запросы `HEAD` и CORS preflight не засоряют журнал.

Изменения аккаунтов, сессий и сохранение этапов запуска фиксируются с аудитом
в одной транзакции. Команду внешнему устройству откатить нельзя: если запись
такого HTTP-события в БД не удалась, ошибка `AUDIT WRITE FAILED` попадает в
серверный лог, а уже выполненная команда не предлагается к повтору как сбой.
Для резервного копирования сохраняйте БД. Аудит хранится 30 дней:
`AUDIT_RETENTION_DAYS=30` задаёт срок в днях (целое число от 1 до 36500).
При запуске бэкенда и затем раз в сутки фоновая задача удаляет события
строго старше этого срока порциями по 500 записей с отдельной транзакцией
на порцию. Поэтому между проверками записи могут храниться до суток сверх
срока. Ошибка очистки попадает в серверный лог; следующая попытка выполняется
через сутки. Аккаунты, OAuth-привязки и история запусков не затрагиваются.
В SQLite освободившиеся страницы используются повторно; размер файла БД
после удаления может не уменьшиться. Блокирующий `VACUUM` автоматически
не запускается. API редактирования/очистки аудита нет. Пользователь с прямым
доступом к файлу БД по-прежнему может менять её содержимое.

## Документация API (Swagger)

| URL | Что это |
|-----|---------|
| `http://localhost:8000/docs` | Swagger UI — запросы к бэку можно отправлять прямо из браузера («Try it out») |
| `http://localhost:8000/redoc` | ReDoc — read-only справка по контрактам |
| `http://localhost:8000/openapi.json` | сама схема OpenAPI 3 |

В схеме для каждой операции описано:

- **структура успешного ответа** (`RoomPlan`, `PreviewResult`, `RunPayload`, `Fault`, …) с живым примером;
- **конверт ошибок** (Часть 2 §1.1) для релевантных статусов — 400/404/409/422/502/504 с примером и кодом;
- **заголовки** `X-Simulate-Error` и `Idempotency-Key` — заполняются прямо в форме Swagger;
- **SSE** `/api/v1/runs/{runId}/events` — в Swagger поток не показывается, проверять через `curl -N`.

Пример флоу в Swagger: `GET /api/v1/room` → `POST .../modes/hybrid/preview`
(запомнить `preview_hash`) → `POST .../runs` (вставить hash + `Idempotency-Key`)
→ `GET /api/v1/runs/{runId}`.

## Ключевые эндпоинты

| Метод | Путь | Контракт |
|-------|------|----------|
| GET | `/healthz`, `/readyz`, `/metrics` | C-08 |
| GET | `/api/v1/room` · `/classrooms` · `/classrooms/{id}` · `/state` | C-01 |
| GET | `/api/v1/classrooms/{id}/modes` · `/modes/{modeId}` | C-01 |
| POST | `/api/v1/classrooms/{id}/modes/{modeId}/preview` | C-01 |
| POST | `/api/v1/classrooms/{id}/runs` (Idempotency-Key) | C-01 |
| GET | `/api/v1/runs` · `/runs/{runId}` · `/runs/{runId}/steps` | C-02 |
| POST | `/api/v1/classrooms/{id}/devices/{deviceId}/commands` | C-01 §2.5 |
| GET/POST | `/api/v1/auth/*` | C-07 |
| * | `/api/v1/operator/*` (faults, occupancy, reset, health, summary) | C-06 |
| * | `/api/v1/assistant/*` | — |
| * | `/api/v1/admin/users` | — |
| GET | `/admin` · `/api/v1/admin/audit` | Админка / аудит (данные только для admin) |
| GET/POST | `/oauth/authorize` · `/oauth/token` · `/oauth/revoke` | C-05 |
| HEAD/GET/POST | `/v1.0/` · `/user/devices` · `query` · `action` · `unlink` | C-04 |

## Реальный движок (без моков preview/runs)

`app/deps.py` — composition root: отдельные `InMemoryAdapter`, `ClassroomEngine`
и ограниченный аудиторией `RunRepository` для каждой аудитории.

- **Каталог режимов** — матрицы Части 3 §11: arrival/lecture/hybrid/break/finish, 8 шагов, `critical` по `critical_device_ids`.
- **Preview** — читает живое состояние, считает diff `before→target`, выдаёт подписанный `preview_hash` (32 hex, привязан к аудитории, состоянию и сроку). TTL — 15 мин; после перезапуска сервера нужен новый preview. Предусловия:
  - lecture `presence_warning` (D11) → warning `presence_absent`;
  - hybrid `read_check` [D02, D04] → при недоступности `blocking_reasons=["read_check_failed"]`, `can_apply=false`;
  - finish `motion_quiet_5min` (D11 + `presence_minutes ≥ 5`) → warning `motion_not_quiet`.
- **Apply (`POST /runs`)** — проверяет preview и возвращает созданный запуск со статусом `running` (201), не дожидаясь выполнения. Прогресс доступен через `GET /runs/{id}` и SSE; итог — `applied|failed`. Независимые шаги идут параллельно, проектор и экран — последовательно. Повтор `Idempotency-Key` → 200 + тот же run; другой body → 409 `idempotency_mismatch`. Просроченный preview → 410 `preview_expired`, устаревший → 409 `preview_stale`.
- **Конкурентные изменения** — пока выполняется запуск, ручная команда, reset, изменение присутствия или faults в той же аудитории возвращают 409 `run_in_progress`; запуск также запрещён во время этих операций. Команды Яндекса используют ту же блокировку и возвращают `DEVICE_BUSY`. Другие аудитории работают независимо. Блокировка действует только внутри одного процесса: запускайте бэкенд с одним worker. При перезапуске незавершённый запуск помечается `failed` с `run_interrupted`; состояние приборов необходимо проверить.
- **Команды приборов** — реальный `adapter.execute` (валидация, readonly → 409, неверное значение → 422).

### Примеры для фронта
```
POST .../modes/hybrid/preview
  → 200: preview_hash (32 hex), 8 шагов, summary, expires_at
  → 200 can_apply=false + blocking_reasons  (например после fault D02)

POST .../runs  {mode_id, preview_hash, ack_warnings}  + Idempotency-Key
  → 201 status=running, counters, steps, poll_url
  → 409 preview_stale | idempotency_mismatch | run_in_progress; 410 preview_expired
  → 422 warnings_unacked | precondition_failed

GET  /api/v1/runs/{runId} → журнал: status, counters, outcome_message, steps с error_text/manual_hint
```

### Инъекция сбоев (Operator API, S7)
```
POST /api/v1/operator/classrooms/{id}/simulator/faults
  {device_id, kind: unavailable|latency|error, value_ms?, error_code?, ttl_seconds?}
  → 201 {id, active, expires_at, created_by}
  unavailable → read: reachable=false; команда → 502 adapter_unreachable
  latency value_ms > 3000 → 504 device_timeout
  error error_code → код из реестра (например 422 invalid_value)
  несколько faults одного прибора: приоритет unavailable → error → latency

GET  .../simulator/faults          → {items, broken_devices}
DELETE /api/v1/operator/simulator/faults/{faultId} → {active: false}

POST .../simulator/occupancy  {detected, presence_minutes} → D11 motion (+ presence_minutes)
POST .../simulator/reset      → seed + faults_cleared + runs_cleared («чистый старт»)
GET  .../adapter/health       → ok|degraded + devices с last_error
GET  /api/v1/operator/summary?window=1h → runs/adapter/errors
```

## Моки и ошибки для фронта

### Данные: `GET /api/v1/room`
Полный план аудитории из seed: 3 зоны (Z1–Z3), 12 приборов (D01–D12), у каждого — `state`, `status` (`on|off|unavailable`), `managability`, `updated_at`, `source`. `state_version` = сумма версий приборов; `adapter_health` учитывает активные faults.

### Принудительная ошибка (для верстки алертов)
Эндпоинты с зависимостью `simulate_error` — `preview`, `POST/GET runs`,
`devices/{id}/commands`, `simulator/faults`, `simulator/occupancy` — с заголовком
`X-Simulate-Error: <code>` вернут конверт ошибки:
```
X-Simulate-Error: preview_stale | run_in_progress | invalid_value |
                  adapter_unreachable | device_timeout | not_found | ...
```
Заголовок виден в Swagger (`/docs`) как поле формы — можно тыкать без curl.

### Формат ошибки (Часть 2 §1.1) — один на весь API
```json
{ "error": { "code": "preview_stale", "message": "Состояние аудитории...",
             "details": {...}, "request_id": "...", "retryable": false } }
```
Ошибки валидации тела — 400 `validation_error`, неизвестный путь — 404 `not_found`.
`request_id` дублируется в заголовке `X-Request-Id`.

## Frontend

См. `frontend/README.md` (React + Vite, `http://localhost:5173`, CORS уже разрешён).
