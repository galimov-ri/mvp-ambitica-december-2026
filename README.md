# mvp-ambitica-december-2026

**Амбитика · черновик indoor-предложения для байера.** Из текста брифа и переданного среза каталога получить обоснованный подбор, обсудить правки, скачать смету в рублях и увидеть, что проверить вручную.

В репозитории есть FastAPI, PostgreSQL, веб на основе Ambitica_Demo, бот Telegram, адаптер GigaChat, локальный разбор брифов и экспорт XLSX. Учебные данные и макет сметы позволяют пройти сценарий до получения доступов.

## Запуск демо

Из корня в Bash с Python 3.12, uv, Node.js 22.12+ и Docker Compose. При первой установке задайте POSTGRES_PASSWORD через окружение. Команда ниже создаёт локальный пароль и сохраняет его в игнорируемом .env при отсутствии файла. Повторный запуск использует тот же пароль.

```bash
mkdir -p .local
if [ ! -e .env ]; then (umask 077 && printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" > .env); fi
export POSTGRES_PASSWORD="$(sed -n 's/^POSTGRES_PASSWORD=//p' .env)"
export DATABASE_URL="postgresql+psycopg://ambitica:$POSTGRES_PASSWORD@127.0.0.1:55432/ambitica"
export AMBITICA_MODE=demo AMBITICA_AI=local
docker compose up -d --wait db
uv sync --frozen
uv run alembic upgrade head
if [ ! -f .local/demo.xlsx ]; then uv run python -m tools.catalog --sample .local/demo.xlsx; fi
uv run python -m tools.catalog --file .local/demo.xlsx --activate
npm ci --prefix apps/web
npm --prefix apps/web run build
uv run uvicorn apps.api.main:app --no-access-log
```

Откройте локальный порт 8000. Первый визит в учебном режиме создаёт пример NORD. Для существующей PostgreSQL 16 достаточно своего DATABASE_URL с драйвером postgresql+psycopg и команд начиная с установки зависимостей, с теми же AMBITICA_MODE и AMBITICA_AI. Демо предназначено только для синтетики. Чтобы завершить работу, нажмите Ctrl+C и выполните `docker compose stop db` для базы Compose.

[Инструкция байера](docs/buyer.md) · [Каталог, ключи, тесты и пилот](ops/README.md) · [Результаты проверки](tests/results.md) · [Сценарий презентации](docs/demo.md)

## С чего начать

Каждое изменение кода начинается с создания или правки спецификации поведения. Пример для первого шага — [SPEC-001 · создание и чтение диалога](docs/specs/SPEC-001-conversation.md).

Для обсуждения с командой откройте [сравнение технологий и обоснование выбора для MVP](docs/stack-options.md).

1. [Правила команды и стек](AGENTS.md) → [требования и свидетельства встречи](docs/requirements.md).
2. [Единая архитектура](docs/architecture.md) → [последовательность генерации](docs/mvp.md). Выберите первый незавершённый шаг по его критерию выхода.
3. Откройте локальные AGENTS.md по пути к каждому изменяемому файлу. Подберите [навык](.agents/skills/README.md), [проверку](tests/acceptance.md) и при необходимости [инструмент](tools/README.md).

Для продолжения примените $mvp-step и сверьтесь с открытыми условиями в отчёте проверки.

## Распределение работы

| Направление | Рабочие области |
|---|---|
| Координатор, требования, сборка и приёмка | [Документация](docs/AGENTS.md), [API](apps/api/AGENTS.md), [Git, CI и поставка](ops/AGENTS.md) |
| Данные и хранение истории | [Каталог, импорт, кейсы, репозитории](modules/data/AGENTS.md) |
| AI и качество | [GigaChat и подбор](modules/ai/AGENTS.md), [общие проверки](tests/AGENTS.md) |
| Продукт и дизайн | [Web](apps/web/AGENTS.md), [Telegram](apps/telegram/AGENTS.md) |
| Медиаплан и смета | [Расчёты и редакции](modules/planning/AGENTS.md), [XLSX](modules/export/AGENTS.md) |

Каждый владелец отвечает за тесты, документацию и совместимость своего участка. Передача заказчику и публикация выполняются отдельно по согласованию.
