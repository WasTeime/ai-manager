import asyncio
import logging
import os
from pathlib import Path

import uvicorn
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from config import settings

# WEB LAYER
from presentation.web.app import create_app

# DATA LAYER
from data_layer.repositories.chroma_knowledge_repository import ChromaKnowledgeRepository
from data_layer.repositories.sqlite_message_repository import (
    SQLiteMessageRepository,
    SQLiteEscalationRepository,
    SQLiteStatisticsRepository,
    SQLiteLeadRepository,
)
from data_layer.repositories.ai_provider import AIProvider
from data_layer.repositories.business_profile_repository import JsonBusinessProfileRepository
from data_layer.settings_store import BotSettingsStore, set_active_store
from data_layer.database.init_db import init_database, is_database_empty, migrate_database

# DOMAIN LAYER
from domain.services.question_service import QuestionService
from domain.services.escalation_service import EscalationService
from domain.services.learning_service import LearningService
from domain.services.dialog_service import DialogService
from domain.services.business_context_service import BusinessContextService
from domain.services.lead_service import LeadService

# PRESENTATION LAYER
from presentation.telegram.handlers.user import router as user_router, setup_services as user_setup
from presentation.telegram.handlers.manager import router as manager_router, setup_services as manager_setup
from presentation.telegram.middlewares.role_middleware import RoleMiddleware
from presentation.telegram.middlewares.logging_middleware import LoggingMiddleware
from presentation.telegram.handlers.notifications.escalation import notify_managers_about_escalation
from presentation.dispatch import register_sender, register_escalation_notifier

import json

class JsonFormatter(logging.Formatter):
    def format(self, record):
        log = {
            "time": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Добавляем всё что передано в extra
        for key, val in record.__dict__.items():
            if key not in ('msg', 'args', 'levelname', 'levelno', 'pathname',
                           'filename', 'module', 'exc_info', 'exc_text',
                           'stack_info', 'lineno', 'funcName', 'created',
                           'msecs', 'relativeCreated', 'thread', 'threadName',
                           'processName', 'process', 'name', 'message'):
                log[key] = val
        return json.dumps(log, ensure_ascii=False)


def setup_logging() -> logging.Logger:
    """Настраивает логирование (JSON в файл + текст в консоль)."""
    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)
    log_path = Path(settings.log_path)
    os.makedirs(log_path.parent, exist_ok=True)

    file_handler = logging.FileHandler(log_path, encoding='utf-8')
    file_handler.setFormatter(JsonFormatter())

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))

    logging.basicConfig(level=log_level, handlers=[file_handler, stream_handler])
    return logging.getLogger(__name__)


async def init_services() -> dict:
    """Создаёт data layer и доменные сервисы один раз; общие для всех каналов.

    Возвращает dict сервисов, который внедряется и в Telegram, и в веб-слой
    (FastAPI), чтобы все каналы работали поверх одного ядра.
    """
    logger = logging.getLogger(__name__)

    # === DATA LAYER ===
    knowledge_repo = ChromaKnowledgeRepository(settings.chroma_path)
    message_repo = SQLiteMessageRepository(settings.db_path)
    escalation_repo = SQLiteEscalationRepository(settings.db_path)
    statistics_repo = SQLiteStatisticsRepository(settings.db_path)
    lead_repo = SQLiteLeadRepository(settings.db_path)
    business_profile_repo = JsonBusinessProfileRepository(settings.business_profile_file)
    bot_settings_store = BotSettingsStore(settings.bot_settings_file)
    set_active_store(bot_settings_store)  # доступ из Telegram-слоя (роли, уведомления)
    ai_provider = AIProvider(settings.ai_api_key, settings.ai_model)

    # Инициализация БД только если таблицы ещё не созданы
    if await is_database_empty(settings.db_path):
        await init_database(settings.db_path)
        logger.info("База данных создана и инициализирована")
    else:
        logger.info("База данных уже существует, пропускаем инициализацию")

    # Идемпотентные миграции схемы (добавление недостающих колонок) — на каждом старте
    await migrate_database(settings.db_path)

    # Проверяем базу знаний
    count = await knowledge_repo.get_count()
    logger.info(f"База знаний: {count} записей")

    if count == 0:
        knowledge_file = Path(settings.knowledge_file)
        if knowledge_file.exists():
            loaded = await knowledge_repo.load_from_json(str(knowledge_file))
            logger.info(f"База знаний загружена из JSON: {loaded} записей")
        else:
            logger.warning(f"База знаний пуста и файл {knowledge_file} не найден")

    # === DOMAIN LAYER ===
    dialog_service = DialogService()
    question_service = QuestionService(knowledge_repo, message_repo, ai_provider, business_profile_repo)
    escalation_service = EscalationService(escalation_repo)
    learning_service = LearningService(knowledge_repo)
    business_context_service = BusinessContextService(ai_provider, knowledge_repo, business_profile_repo)
    lead_service = LeadService(lead_repo)

    return {
        "question_service": question_service,
        "escalation_service": escalation_service,
        "learning_service": learning_service,
        "dialog_service": dialog_service,
        "lead_service": lead_service,
        "statistics_repo": statistics_repo,
        "knowledge_repo": knowledge_repo,
        "business_context_service": business_context_service,
        "business_profile_repo": business_profile_repo,
        "bot_settings_store": bot_settings_store,
    }


async def run_telegram(services: dict) -> None:
    """Запускает Telegram-бота (aiogram polling) поверх общих сервисов.

    Токен берётся из админ-панели (data/bot_settings.json) с приоритетом над .env.
    Если токен нигде не задан — polling не запускаем (работает только веб-панель,
    где токен можно указать; затем перезапустить приложение).
    """
    logger = logging.getLogger(__name__)

    token = await services["bot_settings_store"].get_token() or settings.telegram_bot_token
    if not token:
        logger.warning("Токен Telegram-бота не задан (ни в админ-панели, ни в .env) — "
                       "polling не запущен. Укажите токен в админ-панели и перезапустите приложение.")
        return

    bot = Bot(token=token)
    storage = MemoryStorage()
    dp = Dispatcher(storage=storage)

    # Внедряем зависимости
    user_setup(services["question_service"], services["escalation_service"],
               services["dialog_service"], services["lead_service"])
    manager_setup(services["learning_service"], services["escalation_service"], services["statistics_repo"])

    # Кросс-канальная доставка: Telegram-отправитель ответов и уведомление менеджеров.
    # VK-канал регистрирует свой отправитель сам (presentation/web/vk/router.py).
    register_sender("telegram", lambda uid, text: bot.send_message(chat_id=uid, text=text))

    async def _notify_escalation(escalation_id, user_id, username, question, channel):
        await notify_managers_about_escalation(bot, escalation_id, user_id, username, question, channel)
    register_escalation_notifier(_notify_escalation)

    # Middleware
    dp.message.middleware(RoleMiddleware())
    dp.callback_query.middleware(RoleMiddleware())
    dp.message.middleware(LoggingMiddleware())

    # Роутеры
    dp.include_router(user_router)
    dp.include_router(manager_router)

    logger.info("🤖 Telegram-бот запущен!")

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


async def run_fastapi(services: dict) -> None:
    """Запускает FastAPI (uvicorn) для веб-каналов поверх общих сервисов."""
    logger = logging.getLogger(__name__)

    app = create_app(services)
    config = uvicorn.Config(
        app,
        host=settings.fastapi_host,
        port=settings.fastapi_port,
        log_level=settings.log_level.lower(),
    )
    server = uvicorn.Server(config)

    logger.info(f"🌐 FastAPI запущен на {settings.fastapi_host}:{settings.fastapi_port}")
    await server.serve()


async def main():
    logger = setup_logging()
    logger.info("Запуск приложения...")

    services = await init_services()

    # Telegram polling и FastAPI работают параллельно поверх общих сервисов
    await asyncio.gather(
        run_telegram(services),
        run_fastapi(services),
    )


if __name__ == '__main__':
    asyncio.run(main())
