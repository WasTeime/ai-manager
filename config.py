from pydantic_settings import BaseSettings
from pydantic import Field, validator
from typing import List
import os
from pathlib import Path


class Settings(BaseSettings):
    """Настройки приложения"""

    # ==================== TELEGRAM ====================
    # Необязателен: токен можно задать через админ-панель (data/bot_settings.json),
    # значение оттуда имеет приоритет. Если не задан ни там, ни тут — polling не стартует.
    telegram_bot_token: str | None = Field(None, alias='TELEGRAM_BOT_TOKEN')

    # ==================== AI PROVIDER ====================
    ai_provider: str | None = Field(None, alias='AI_PROVIDER')
    ai_api_key: str | None = Field(None, alias='AI_API_KEY')
    ai_model: str | None = Field(None, alias='AI_MODEL')

    proxy_api_url: str | None = Field(None, alias='PROXY_API_MODEL_URL')

    # ==================== МЕНЕДЖЕРЫ ====================
    manager_ids_str: str | None = Field(None, alias='MANAGER_IDS')

    # ==================== VK ====================
    vk_token: str | None = Field(None, alias='VK_TOKEN')              # токен группы VK
    vk_confirm_string: str | None = Field(None, alias='VK_CONFIRM_STRING')  # строка подтверждения Callback API
    vk_secret: str | None = Field(None, alias='VK_SECRET')            # секрет для проверки подписи
    vk_api_version: str = Field('5.199', alias='VK_API_VERSION')      # версия VK API для messages.send

    # ==================== ВЕБ-ПАНЕЛИ / FASTAPI ====================
    manager_token: str | None = Field(None, alias='MANAGER_TOKEN')    # токен доступа к панели менеджера
    admin_token: str | None = Field(None, alias='ADMIN_TOKEN')        # пароль входа в админ-панель
    admin_username: str = Field('admin', alias='ADMIN_USERNAME')      # логин входа в админ-панель
    jwt_secret: str | None = Field(None, alias='JWT_SECRET')          # ключ подписи JWT (по умолчанию = ADMIN_TOKEN)
    jwt_ttl_hours: int = Field(168, alias='JWT_TTL_HOURS')            # срок жизни JWT в часах (по умолчанию 7 дней)
    fastapi_host: str = Field('0.0.0.0', alias='FASTAPI_HOST')
    fastapi_port: int = Field(8000, alias='FASTAPI_PORT')

    # ==================== РАБОЧИЕ ЧАСЫ ====================
    work_start: str = Field('09:00', alias='WORK_START')
    work_end: str = Field('21:00', alias='WORK_END')
    timezone: str = Field('Europe/Moscow', alias='TIMEZONE')

    # ==================== ПУТИ ====================
    base_dir: Path = Path(__file__).parent.resolve()

    db_path: str = Field('data/bot.db', alias='DB_PATH')
    chroma_path: str = Field('data/chroma_db', alias='CHROMA_PATH')
    knowledge_file: str = Field('data/knowledge_base.json', alias='KNOWLEDGE_FILE')
    business_profile_file: str = Field('data/business_profile.json', alias='BUSINESS_PROFILE_FILE')
    bot_settings_file: str = Field('data/bot_settings.json', alias='BOT_SETTINGS_FILE')

    # Добавляем путь к модели
    model_onnx_path: str = Field('data/model_onnx', alias='MODEL_ONNX_PATH')

    log_path: str = Field('data/logs/bot.log', alias='LOG_PATH')

    # ==================== AI НАСТРОЙКИ ====================
    confidence_threshold: float = Field(0.7, alias='CONFIDENCE_THRESHOLD')
    # 5, а не 3: составные вопросы («что научится делать И сколько стоит») требуют
    # фактов из разных записей базы. При top-3 запись про цену (ранг 3–4) выпадала из
    # выборки, и бот не мог ответить про стоимость. Нерелевантное всё равно режет
    # relevance_threshold ниже, так что лишние результаты не «засоряют» контекст.
    max_search_results: int = Field(5, alias='MAX_SEARCH_RESULTS')
    # Порог релевантности RAG: записи с distance больше — отбрасываются как нерелевантные,
    # чтобы модель не «додумывала» ответ из не относящегося к вопросу контекста.
    # Калибровка ONNX-модели: реальные совпадения ~0.29–0.32, промахи — 0.35+.
    relevance_threshold: float = Field(0.40, alias='RELEVANCE_THRESHOLD')

    # ==================== ЧАНКИНГ ДОКУМЕНТОВ (админ-панель) ====================
    chunk_size: int = Field(500, alias='CHUNK_SIZE')       # размер чанка в символах
    chunk_overlap: int = Field(50, alias='CHUNK_OVERLAP')  # перекрытие между чанками

    # ==================== СТАТИСТИКА ====================
    # Пауза между сообщениями пользователя больше этого порога (мин) начинает новую
    # сессию диалога — основа метрики «среднее время общения» и топа сессий.
    session_gap_minutes: int = Field(30, alias='SESSION_GAP_MINUTES')

    # ==================== РАЗРАБОТКА ====================
    debug: bool = Field(False, alias='DEBUG')
    log_level: str = Field('INFO', alias='LOG_LEVEL')

    @property
    def manager_ids(self) -> List[int]:
        """Парсит ID менеджеров из строки"""
        if not self.manager_ids_str:
            return []
        return [int(id.strip()) for id in self.manager_ids_str.split(',') if id.strip().isdigit()]

    def validate_api_keys(self):
        """Проверяет наличие нужных API ключей"""
        if self.ai_provider is None or self.ai_api_key is None:
            raise ValueError("AI_API_KEY не указан в .env")

    class Config:
        env_file = '.env'
        env_file_encoding = 'utf-8'
        case_sensitive = False
        protected_namespaces: ()
        extra = 'ignore'


# ==================== ИНИЦИАЛИЗАЦИЯ ====================

# Создаём глобальный объект настроек
settings = Settings()

# Валидация API ключей
settings.validate_api_keys()

# Экспортируем settings
__all__ = ['settings']