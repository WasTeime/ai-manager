"""FastAPI-приложение — общий веб-слой для всех не-Telegram каналов.

Здесь собираются роутеры веб-каналов (VK, виджет, панель менеджера,
панель администратора). Пока подключён только health-check; роутеры каналов
добавляются по мере реализации (см. HANDOFF.md).
"""

from fastapi import FastAPI

from presentation.web.dependencies import set_services
from presentation.web.admin_panel.router import router as admin_router
from presentation.web.vk.router import router as vk_router


def create_app(services: dict) -> FastAPI:
    """Создаёт FastAPI-приложение и внедряет общий dict доменных сервисов."""
    app = FastAPI(title="Soft Skills Bot — Web API")

    # Раздаём сервисы роутерам через Depends(get_services).
    set_services(services)

    @app.get("/health")
    async def health() -> dict:
        """Проверка живости веб-сервера."""
        return {"status": "ok"}

    # Роутеры каналов:
    app.include_router(admin_router)
    app.include_router(vk_router)

    return app
