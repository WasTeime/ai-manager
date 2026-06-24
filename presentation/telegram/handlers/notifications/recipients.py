"""Получатели уведомлений менеджеров: из .env (MANAGER_IDS) + добавленные в админ-панели.

Менеджеры из панели, заданные только по @username (без известного ID), сюда не
попадают, пока их ID не определится (когда менеджер впервые напишет боту).
"""

from config import settings
from data_layer.settings_store import get_active_store


async def manager_recipients() -> list[int]:
    """Числовые ID всех менеджеров для рассылки уведомлений (без дублей)."""
    ids = list(settings.manager_ids)
    store = get_active_store()
    if store is not None:
        for mid in await store.get_manager_ids():
            if mid not in ids:
                ids.append(mid)
    return ids
