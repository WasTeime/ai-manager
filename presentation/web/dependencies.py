"""Внедрение зависимостей для FastAPI-роутеров.

Все веб-каналы (VK, виджет, панели) работают поверх одних и тех же доменных
сервисов, что и Telegram. `main.py` создаёт сервисы один раз и кладёт их сюда
через `set_services`, а роутеры получают их через `Depends(get_services)`.
"""

from fastapi import HTTPException

# Заполняется из main.py через set_services(...) на старте приложения.
_services: dict | None = None


def set_services(services: dict) -> None:
    """Сохраняет общий dict сервисов (вызывается из Composition Root)."""
    global _services
    _services = services


def get_services() -> dict:
    """FastAPI-зависимость: отдаёт общий dict сервисов роутерам."""
    if _services is None:
        raise HTTPException(status_code=503, detail="Сервисы ещё не инициализированы")
    return _services
