<p align="center">
  <img src="docs/images/icon.svg" width="88" height="88" alt="Логотип Specline">
</p>

<h1 align="center">Specline</h1>

<p align="center">
  Локальное веб-приложение в стиле Linear для Spec-Driven Development:<br>
  живые спецификации, задачи, Kanban-доска и MCP для AI-агентов.
</p>

<p align="center">
  <img alt="Python 3.12+" src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white">
  <img alt="PWA" src="https://img.shields.io/badge/PWA-Chrome-5A0FC8?logo=googlechrome&logoColor=white">
  <img alt="MCP" src="https://img.shields.io/badge/MCP-HTTP%20%2B%20stdio-5E6AD2">
  <img alt="Local first" src="https://img.shields.io/badge/данные-только%20на%20вашей%20машине-111827">
</p>

<p align="center">
  <a href="#быстрый-старт">Быстрый старт</a> ·
  <a href="#интерфейс">Интерфейс</a> ·
  <a href="#подключение-ai-агентов-через-mcp">MCP</a> ·
  <a href="docs/spec.md">Спецификация</a>
</p>

<p align="center">
  <img src="docs/images/board.png" alt="Kanban-доска Specline с задачами, метками и бейджами устаревшей спецификации">
</p>

Specline работает у вас на компьютере: без облака, без пароля и без отдельной версии для Windows. Один процесс отдаёт интерфейс, REST API и MCP. Данные лежат в SQLite.

Полная спецификация проекта лежит прямо в репозитории: [`docs/spec.md`](docs/spec.md).

## Возможности

| | |
|---|---|
| **Живые спецификации** | Markdown-документ со статусами `Draft → Review → Approved → In Progress → Done`, историей версий и экспортом в `.md`. Правка утверждённой спецификации повышает версию и помечает незавершённые связанные задачи, пока вы явно не нажмёте «Актуализировано». |
| **Задачи и доска** | Kanban с перетаскиванием и вид «Список». Подзадачи, зависимости `blocks / blocked by`, цветные метки, комментарии, поиск и фильтры. |
| **Планирование** | Циклы и вехи с прогрессом по задачам проекта. |
| **Быстрый интерфейс** | Палитра `Ctrl+K`, горячие клавиши, тёмная и светлая тема, архив с восстановлением. |
| **MCP для агентов** | Cursor, Claude Code, Codex и другие клиенты читают и ведут спецификации и задачи по HTTP или через `stdio`. |
| **PWA** | Chrome ставит Specline как отдельное окно: `Cast, save, and share → Install page as app`. |

## Интерфейс

Спецификация остаётся рядом с задачами: версия, статус и связанные карточки видны на одном экране. Если утверждённый текст изменился, незавершённые задачи получают бейдж «Спека v2 (была v1)».

<p align="center">
  <img src="docs/images/specs.png" alt="Редактор спецификации Specline: Markdown, превью, версия v2 и связанные задачи">
</p>

Тот же список задач открывается компактным видом «Список», сгруппированным по статусам.

<p align="center">
  <img src="docs/images/list.png" alt="Список задач Specline, сгруппированный по статусам Kanban">
</p>

## Требования

- **Python 3.12+** и **[uv](https://docs.astral.sh/uv/)**
- **Node.js 20+** и `npm` — только чтобы собрать веб-интерфейс в `frontend/dist/`

## Быстрый старт

Ubuntu и Windows запускаются одинаково.

1. Клонируйте репозиторий и поставьте зависимости бэкенда:

```bash
git clone <url-репозитория> Specline
cd Specline
uv sync
```

2. Соберите интерфейс:

```bash
cd frontend
npm install
npm run build
cd ..
```

3. Запустите Specline:

```bash
uv run specline
```

Откройте [http://localhost:8420](http://localhost:8420). REST API доступен на `/api/*`, MCP — на `http://localhost:8420/mcp`.

База SQLite по умолчанию хранится в каталоге данных пользователя: `~/.local/share/specline/specline.db` на Linux и `%LOCALAPPDATA%\specline\specline.db` на Windows. Путь можно задать флагом `--db` или переменной `SPECLINE_DB_PATH`.

## Установка как приложения

Отдельная сборка под Windows не нужна.

1. Запустите `uv run specline` и откройте `http://localhost:8420` в Google Chrome.
2. Меню Chrome: **Cast, save, and share → Install page as app** (в русском Chrome: *Транслировать, сохранить и поделиться → Установить страницу как приложение*).
3. Specline откроется в отдельном окне со своей иконкой.

## Подключение AI-агентов через MCP

### Streamable HTTP

Сервер уже запущен командой `uv run specline`. Добавьте его в настройки MCP, например в `~/.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "specline": {
      "url": "http://localhost:8420/mcp"
    }
  }
}
```

### stdio

Агент поднимает MCP сам и работает с той же SQLite-базой, даже если веб-сервер выключен:

```json
{
  "mcpServers": {
    "specline": {
      "command": "uv",
      "args": ["run", "--directory", "/путь/к/Specline", "specline", "mcp"]
    }
  }
}
```

## Разработка и проверка

```bash
# Интерфейс: типы, сборка и тесты
cd frontend
npm run typecheck
npm run build
npm test
cd ..

# Бэкенд, MCP, PWA и линтер
uv run pytest -v
uv run ruff check src tests
```

## Документация

- [`docs/spec.md`](docs/spec.md) — спецификация MVP
- [`docs/README.md`](docs/README.md) — индекс документации
- [`AGENTS.md`](AGENTS.md) — карта кода и команды для агентов
