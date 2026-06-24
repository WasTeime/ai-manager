import logging
from aiogram import Bot
from presentation.telegram.handlers.notifications.recipients import manager_recipients

logger = logging.getLogger(__name__)


_CHANNEL_LABELS = {"telegram": "Telegram", "vk": "ВКонтакте"}


async def notify_managers_about_escalation(
        bot: Bot,
        escalation_id: int,
        user_id: int,
        username: str,
        question: str,
        channel: str = "telegram",
):
    from presentation.telegram.keyboards.manager_keyboards import get_escalation_keyboard

    channel_label = _CHANNEL_LABELS.get(channel, channel)
    text = (
        f"🔔 <b>Новый вопрос требует внимания!</b>\n\n"
        f"📡 Канал: {channel_label}\n"
        f"👤 Пользователь: {username} (ID: {user_id})\n"
        f"❓ Вопрос: {question}"
    )

    for manager_id in await manager_recipients():
        try:
            await bot.send_message(
                chat_id=manager_id,
                text=text,
                parse_mode="HTML",
                reply_markup=get_escalation_keyboard(escalation_id, user_id)
            )
        except Exception:
            logger.exception(
                "Не удалось уведомить менеджера об эскалации",
                extra={"manager_id": manager_id, "escalation_id": escalation_id}
            )
