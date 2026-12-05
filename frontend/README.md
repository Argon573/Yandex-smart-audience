# Frontend — Умная аудитория

React 18+/19 + Vite + TypeScript. Пульт Control Plane (S1/S3/S4/S5) и панель оператора симулятора (S7).

## Стек

- Vite + React + TypeScript
- Tailwind CSS v4 + локальные UI-примитивы в стиле shadcn
- Zustand (UI-флоу режимов) + TanStack Query v5 (серверный стейт)
- Lucide Icons, React Router
- REST `/api/v1/*` + SSE `/api/v1/runs/{id}/events`

## Запуск

```bash
# из корня монорепо — бэкенд на :8001
cd backend && uvicorn app.main:app --reload --port 8001

# фронт
cd frontend
npm install
npm run dev   # http://localhost:5173
```

Dev-прокси Vite пробрасывает `/api` → `http://localhost:8001`. CORS бэкенда также разрешает origin `5173`.

## Экраны

| Маршрут | Экран |
|---------|--------|
| `/` | Преподаватель: «Мои места». Администратор: выдача доступа |
| `/places` | Список аудиторий преподавателя |
| `/admin` | Админ-панель: люди, роли, аудитории |
| `/classroom/:id` | Режимы, устройства, план |
| `/preview/:modeId` | Предпросмотр изменений |
| `/executions/:runId` | Применение режима, ошибки, повтор шага |
| `/operator` | Симулятор помех |
