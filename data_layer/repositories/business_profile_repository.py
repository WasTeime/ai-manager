"""Хранилище профиля компании в JSON-файле.

Профиль — это контекст бизнеса (кто, чем занимается, тон общения, цель),
который подставляется в системный промпт бота. По аналогии с knowledge_base.json
лежит в data/ (volume в Docker). Реализует IBusinessProfileRepository.
"""

import json
import logging
from pathlib import Path

from domain.interfaces.repositories import IBusinessProfileRepository

logger = logging.getLogger(__name__)


class JsonBusinessProfileRepository(IBusinessProfileRepository):
    """Профиль компании в одном JSON-файле с кэшем в памяти."""

    def __init__(self, profile_path: str):
        self._path = Path(profile_path)
        self._cache: dict | None = None

    async def get_profile(self) -> dict:
        """Возвращает профиль (из кэша или файла); {} — если файла ещё нет."""
        if self._cache is None:
            self._cache = self._read()
        return dict(self._cache)

    async def save_profile(self, profile: dict) -> None:
        """Полностью заменяет профиль и сбрасывает на диск."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(profile, f, ensure_ascii=False, indent=2)
        self._cache = dict(profile)
        logger.info("Профиль компании сохранён", extra={"fields": list(profile.keys())})

    def _read(self) -> dict:
        if not self._path.exists():
            return {}
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError):
            logger.exception("Не удалось прочитать профиль компании", extra={"path": str(self._path)})
            return {}
