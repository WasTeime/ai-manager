"""Хранилище изменяемых в рантайме настроек бота в JSON-файле.

Сейчас здесь живёт только токен Telegram-бота, задаваемый через админ-панель.
Файл (по аналогии с business_profile.json) лежит в data/ — volume в Docker.
Значение из этого файла имеет приоритет над .env при старте бота.
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class BotSettingsStore:
    """Простое key-value хранилище настроек бота в одном JSON-файле с кэшем."""

    def __init__(self, path: str):
        self._path = Path(path)
        self._cache: dict | None = None

    async def get_token(self) -> str | None:
        """Сохранённый токен Telegram-бота или None, если не задан."""
        return (self._read().get("telegram_bot_token") or "").strip() or None

    async def set_token(self, token: str) -> None:
        """Сохраняет (заменяет) токен Telegram-бота на диск."""
        data = self._read()
        data["telegram_bot_token"] = token.strip()
        self._save(data)
        logger.info("Токен Telegram-бота сохранён через админ-панель")

    # ---- менеджеры ----

    async def get_managers(self) -> list[dict]:
        """Список менеджеров: [{id?: int, username?: str}, ...] (заданных через панель)."""
        return [m for m in (self._read().get("managers") or []) if isinstance(m, dict)]

    async def add_manager(self, manager_id: int | None = None, username: str | None = None) -> None:
        """Добавляет менеджера по ID и/или @username (без дублей)."""
        username = (username or "").lstrip("@").strip().lower() or None
        managers = await self.get_managers()
        for m in managers:
            if manager_id and m.get("id") == manager_id:
                return
            if username and (m.get("username") or "").lower() == username:
                return
        managers.append({"id": manager_id, "username": username})
        data = self._read()
        data["managers"] = managers
        self._save(data)
        logger.info("Менеджер добавлен через админ-панель", extra={"id": manager_id, "username": username})

    async def remove_manager(self, manager_id: int | None = None, username: str | None = None) -> None:
        """Удаляет менеджера по ID или @username."""
        username = (username or "").lstrip("@").strip().lower() or None
        managers = await self.get_managers()
        managers = [
            m for m in managers
            if not ((manager_id and m.get("id") == manager_id)
                    or (username and (m.get("username") or "").lower() == username))
        ]
        data = self._read()
        data["managers"] = managers
        self._save(data)
        logger.info("Менеджер удалён через админ-панель", extra={"id": manager_id, "username": username})

    async def get_manager_ids(self) -> list[int]:
        """Числовые ID менеджеров (у кого он известен)."""
        return [int(m["id"]) for m in await self.get_managers() if m.get("id")]

    async def capture_manager_id(self, username: str, user_id: int) -> bool:
        """Подставляет реальный ID менеджеру, добавленному только по @username.

        Вызывается, когда такой менеджер впервые написал боту. Возвращает True,
        если что-то обновили (тогда уведомления начнут до него доходить).
        """
        username = (username or "").lstrip("@").strip().lower()
        if not username:
            return False
        managers = await self.get_managers()
        changed = False
        for m in managers:
            if (m.get("username") or "").lower() == username and not m.get("id"):
                m["id"] = user_id
                changed = True
        if changed:
            data = self._read()
            data["managers"] = managers
            self._save(data)
            logger.info("ID менеджера определён по @username", extra={"username": username, "id": user_id})
        return changed

    def _save(self, data: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self._cache = data

    def _read(self) -> dict:
        if self._cache is not None:
            return dict(self._cache)
        if not self._path.exists():
            self._cache = {}
            return {}
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._cache = data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError):
            logger.exception("Не удалось прочитать настройки бота", extra={"path": str(self._path)})
            self._cache = {}
        return dict(self._cache)


# Активный экземпляр store, чтобы Telegram-слой (middleware, уведомления) мог брать
# менеджеров, заданных через панель, без проброса зависимости через всю цепочку.
# Устанавливается в main.py при инициализации.
_active_store: "BotSettingsStore | None" = None


def set_active_store(store: "BotSettingsStore") -> None:
    global _active_store
    _active_store = store


def get_active_store() -> "BotSettingsStore | None":
    return _active_store
