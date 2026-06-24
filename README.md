# Telegram Soft Skills Bot

Telegram-бот детской онлайн-школы программирования: AI-консультант, который отвечает
на вопросы клиентов, эскалирует сложные вопросы живому менеджеру и **самообучается** на
его ответах.

## Возможности

- **RAG-ответы.** Вопрос пользователя → поиск в базе знаний (ChromaDB + локальная
  ONNX-модель эмбеддингов) → генерация ответа LLM через OpenRouter.
- **Эскалация.** Если уверенность ответа ниже порога, вопрос передаётся менеджерам в Telegram.
- **Самообучение.** Ответ менеджера сохраняется в базу знаний — на похожие вопросы бот
  отвечает сам.
- **Роли.** Пользователь и менеджер различаются по `MANAGER_IDS`.

## Архитектура

Clean Architecture с инверсией зависимостей. Подробности — в [CLAUDE.md](CLAUDE.md)
и [.claude/rules/](.claude/rules/).

```
domain/             # ядро: сущности, интерфейсы (порты), бизнес-логика (сервисы)
data_layer/         # адаптеры: SQLite, ChromaDB+ONNX, OpenRouter
presentation/
├── telegram/       # aiogram: handlers (user/manager/notifications), middlewares, FSM
└── web/            # FastAPI: VK, веб-виджет, панели менеджера/администратора
main.py             # Composition Root: общие сервисы + параллельный запуск Telegram и FastAPI
config.py           # настройки из .env (pydantic-settings)
```

`main.py` создаёт доменные сервисы один раз и запускает Telegram (aiogram polling)
и веб-слой (FastAPI/uvicorn) параллельно через `asyncio.gather` — оба канала работают
поверх одного ядра.

## Запуск

Требуется Python 3.11+.

```bash
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
python main.py
```

Вспомогательные скрипты:

```bash
python test_connections.py   # проверка подключений (AI, БД, ChromaDB)
python cli_chat.py           # диалог с ботом из консоли, без Telegram
```

### Docker

```bash
docker-compose up -d         # каталог ./data монтируется как volume
```

## Конфигурация (`.env`)

Минимально необходимое:

```
TELEGRAM_BOT_TOKEN=...
AI_API_KEY=...               # ключ OpenRouter
AI_MODEL=...                 # имя модели OpenRouter
MANAGER_IDS=123,456          # Telegram user_id менеджеров через запятую
```

Веб-слой и дополнительные каналы (опционально):

```
FASTAPI_HOST=0.0.0.0
FASTAPI_PORT=8000
VK_TOKEN=...                 # токен группы VK (Callback API)
VK_CONFIRM_STRING=...        # строка подтверждения webhook VK
VK_SECRET=...                # секрет для проверки подписи VK
MANAGER_TOKEN=...            # доступ к панели менеджера
ADMIN_TOKEN=...              # доступ к панели администратора
```

Остальные параметры (с дефолтами) см. в [config.py](config.py): `CONFIDENCE_THRESHOLD`,
`MAX_SEARCH_RESULTS`, `CHUNK_SIZE`, `CHUNK_OVERLAP`, `DB_PATH`, `CHROMA_PATH`, `KNOWLEDGE_FILE`,
`MODEL_ONNX_PATH`, `LOG_PATH`. Полный шаблон — в [.env.example](.env.example).

Артефакты данных (`data/bot.db`, `data/chroma_db/`, `data/logs/`) создаются при первом запуске.

## Админ-панель (`/admin/`)

Веб-панель администратора поверх FastAPI (запускается вместе с ботом, см. `FASTAPI_PORT`).
Вход — по логину/паролю на странице входа; при успешном входе сервер выдаёт **JWT**
(живёт `JWT_TTL_HOURS`, по умолчанию 7 дней), поэтому повторно входить не нужно.
Логин — `ADMIN_USERNAME` (по умолчанию `admin`), пароль — `ADMIN_TOKEN`; JWT подписывается
`JWT_SECRET` (по умолчанию = `ADMIN_TOKEN`).

Открыть: `http://<host>:<FASTAPI_PORT>/admin/` → ввести логин и пароль.

Возможности (три вкладки):
- **Статистика** — сводные метрики бота (сообщения, точность, ожидающие эскалации и т.д.).
- **Документы** — загрузка PDF / DOCX / TXT: текст разбивается на чанки
  (`CHUNK_SIZE` / `CHUNK_OVERLAP`) и попадает в базу знаний; кнопка переиндексации из
  `knowledge_base.json`.
- **База знаний** — просмотр записей с пагинацией и удаление.

## ONNX-модель эмбеддингов

Локальная модель эмбеддингов (~2 ГБ) **не хранится в git** и **не лежит в репозитории** —
это бинарный артефакт. Её нужно положить вручную в каталог `data/model_onnx/`:

```
data/model_onnx/
├── model.onnx              # граф модели
├── model.onnx_data         # веса (~2 ГБ, ONNX external data)
├── tokenizer.json
└── tokenizer_config.json
```

Без этих файлов бот не запустится (`ONNXRussianEmbeddings` бросит `FileNotFoundError`).
Путь к каталогу настраивается через `MODEL_ONNX_PATH`.
