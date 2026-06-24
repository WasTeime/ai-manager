from typing import Callable, Dict, Any, Awaitable
from aiogram import BaseMiddleware
from aiogram.types import Message
import logging

logger = logging.getLogger(__name__)


class LoggingMiddleware(BaseMiddleware):
    """Логирует все входящие сообщения"""

    async def __call__(
            self,
            handler: Callable[[Message, Dict[str, Any]], Awaitable[Any]],
            event: Message,
            data: Dict[str, Any]
    ) -> Any:
        user = event.from_user
        role = "manager" if data.get('is_manager') else "user"

        logger.info(
            f"{role} User {user.id} (@{user.username}): {event.text}"
        )

        return await handler(event, data)