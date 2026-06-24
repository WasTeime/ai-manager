from typing import Callable, Dict, Any, Awaitable
from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from config import settings
from data_layer.settings_store import get_active_store


class RoleMiddleware(BaseMiddleware):
    """
    Middleware для определения роли пользователя
    Добавляет в data информацию о роли перед вызовом handler'а.

    Менеджеры берутся из .env (MANAGER_IDS) и из админ-панели (по ID или @username).
    Если менеджер задан только по @username — при первом его сообщении подхватываем
    его реальный ID (тогда уведомления начнут до него доходить).
    """

    async def __call__(
            self,
            handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
            event: TelegramObject,
            data: Dict[str, Any]
    ) -> Any:
        if hasattr(event, 'from_user'):
            user_id = event.from_user.id
            username = (getattr(event.from_user, 'username', None) or '').lower()

            is_manager = user_id in settings.manager_ids

            store = get_active_store()
            if store is not None:
                if user_id in await store.get_manager_ids():
                    is_manager = True
                elif username:
                    # менеджер, добавленный по @username — распознаём и фиксируем его ID
                    usernames = [
                        (m.get('username') or '').lower()
                        for m in await store.get_managers()
                    ]
                    if username in usernames:
                        is_manager = True
                        await store.capture_manager_id(username, user_id)

            data['is_manager'] = is_manager
            data['user_role'] = 'manager' if is_manager else 'user'
            data['user_id'] = user_id

        return await handler(event, data)