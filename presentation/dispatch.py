"""Кросс-канальная доставка ответов и уведомлений менеджерам.

Развязывает каналы между собой: ответ менеджера (он работает в Telegram) нужно
доставить пользователю в ТОТ канал, из которого пришёл вопрос (Telegram или VK).
Чтобы `presentation/telegram` и `presentation/web/vk` не импортировали друг друга,
каждый канал регистрирует здесь свою функцию отправки, а отправитель ответа лишь
вызывает `deliver(channel, ...)`. Регистрация выполняется в Composition Root.
"""

import logging
from typing import Awaitable, Callable

logger = logging.getLogger(__name__)

# channel -> async (user_id: int, text: str) -> None
_senders: dict[str, Callable[[int, str], Awaitable[None]]] = {}

# Уведомление менеджеров о новой эскалации (реализация — в Telegram-слое).
# async (escalation_id, user_id, username, question, channel) -> None
_escalation_notifier: Callable[..., Awaitable[None]] | None = None


def register_sender(channel: str, send_fn: Callable[[int, str], Awaitable[None]]) -> None:
    """Регистрирует функцию отправки сообщения пользователю для канала."""
    _senders[channel] = send_fn


def register_escalation_notifier(notifier: Callable[..., Awaitable[None]]) -> None:
    """Регистрирует функцию уведомления менеджеров об эскалации."""
    global _escalation_notifier
    _escalation_notifier = notifier


async def deliver(channel: str, user_id: int, text: str) -> bool:
    """Доставляет текст пользователю в указанный канал. True — если отправлено."""
    send_fn = _senders.get(channel)
    if send_fn is None:
        logger.error("Нет отправителя для канала", extra={"channel": channel, "user_id": user_id})
        return False
    try:
        await send_fn(user_id, text)
        return True
    except Exception:
        logger.exception(
            "Не удалось доставить сообщение пользователю",
            extra={"channel": channel, "user_id": user_id},
        )
        return False


async def notify_managers(
    escalation_id: int, user_id: int, username: str, question: str, channel: str
) -> None:
    """Уведомляет менеджеров об эскалации (если нотификатор зарегистрирован)."""
    if _escalation_notifier is None:
        logger.warning("Нотификатор эскалаций не зарегистрирован", extra={"escalation_id": escalation_id})
        return
    await _escalation_notifier(escalation_id, user_id, username, question, channel)
