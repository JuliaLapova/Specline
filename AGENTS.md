# Specline

Локальное веб-приложение (PWA) в стиле Linear для Spec-Driven Development: живые версионные спецификации, задачи, Kanban-доска, циклы, вехи и MCP-сервер для AI-агентов.

## Архитектура и папки

- `src/specline/` — Python 3.12+ (`uv`) backend:
  - `config.py` — разрешение кроссплатформенного пути к SQLite (`--db`, `SPECLINE_DB_PATH` или каталог данных ОС) и пути к `frontend/dist/`.
  - `models.py` — доменные статусы, приоритеты и Pydantic-схемы.
  - `db.py` — слой SQLite (`WAL` + `busy_timeout=5000`, `foreign_keys=ON`), версионирование спецификаций, вычисление `spec_outdated`, защита от циклов в зависимостях и подзадачах, мягкое удаление (`deleted_at`).
  - `mcp_server.py` — `MCPServer` (полный CRUD + `acknowledge_spec_update` + архив).
  - `api.py` — FastAPI REST API (`/api/*`), Streamable HTTP MCP (`/mcp`) и раздача собранного PWA/SPA из `frontend/dist/`.
  - `cli.py` — CLI-вход `specline` (веб + HTTP MCP) и `specline mcp` (`stdio`).
- `frontend/` — React 19 + TypeScript + Vite + PWA (`public/manifest.webmanifest`, `public/sw.js`, `public/icons/`), сборка в `frontend/dist/`.
- `tests/` — pytest-тесты backend, MCP (HTTP и `stdio`) и PWA/статики.

## Команды сборки, тестов и запуска

Выполнять из корня репозитория (для фронтенда на этой машине `node`/`npm` лежат в `~/.local/bin`):

- **Установка зависимостей backend**: `uv sync`
- **Установка зависимостей frontend**: `cd frontend && PATH="$HOME/.local/bin:$PATH" npm install`
- **Проверка типов, сборка и тесты frontend**:
  `cd frontend && PATH="$HOME/.local/bin:$PATH" npm run typecheck && PATH="$HOME/.local/bin:$PATH" npm run build && PATH="$HOME/.local/bin:$PATH" npm test`
- **Тесты и линтер backend + MCP + PWA** (требуют собранного `frontend/dist/` для `test_pwa_and_static.py`):
  `uv run pytest -v && uv run ruff check src tests`
- **Запуск приложения** (UI + REST API + HTTP MCP на `http://localhost:8420`):
  `uv run specline`
- **Запуск MCP через `stdio`**:
  `uv run specline mcp` (или `uv run specline mcp --db /path/to/specline.db`)

## Ограничения и правила работы

- Приложение работает локально без авторизации и паролей; не добавлять внешние сервисы или Docker как обязательную зависимость.
- Репозиторий публичный: `/docs/plans/`, `/docs/decisions.md`, `/docs/decisions-archive.md`, `.tmp/`, локальные `.db`-файлы и `frontend/dist/` остаются в `.gitignore` и не должны попадать в коммиты; в публичных документах не ссылаться на локальные планы.
- Правка `Approved`/`In Progress`-спецификации сохраняет её статус, увеличивает версию и помечает незавершённые привязанные задачи (`backlog`, `todo`, `in_progress`, `in_review`) флагом `spec_outdated`; обычное редактирование задачи флаг не сбрасывает — только явный вызов `ack-spec` / `acknowledge_spec_update`.
- Мягкое удаление (`deleted_at`) для проектов, спецификаций и задач — не удалять их безвозвратно по умолчанию.

## Документация

- `docs/README.md` — индекс проектной документации.
- `docs/spec.md` — публичная спецификация MVP (требования, модель SDD, MCP и критерии готовности).
- `README.md` — обзор, установка и быстрый старт для Ubuntu и Windows.
