import logging
from aiogram import Bot
from presentation.telegram.handlers.notifications.recipients import manager_recipients

logger = logging.getLogger(__name__)


async def notify_managers_about_lead(
        bot: Bot,
        user_id: int,
        username: str,
        lead_data: dict,
):
    display_username = f"@{username}" if username else f"id:{user_id}"
    parent_name = lead_data.get("родитель") or display_username

    text = (
        f"🎯 <b>Новая заявка на обучение!</b>\n\n"
        f"👤 Родитель: {parent_name} ({display_username})\n"
        f"👦 Имя ребёнка: {lead_data.get('имя', 'не указано')}\n"
        f"🎂 Возраст: {lead_data.get('возраст', 'не указано')}\n"
        f"🕐 Удобное время: {lead_data.get('время', 'не указано')}\n"
        f"📱 Телефон: {lead_data.get('телефон', 'не указан')}\n\n"
        f"💬 <a href=\"tg://user?id={user_id}\">Написать родителю</a>"
    )

    for manager_id in await manager_recipients():
        try:
            await bot.send_message(manager_id, text, parse_mode="HTML")
        except Exception:
            logger.exception(
                "Не удалось уведомить менеджера о заявке",
                extra={"manager_id": manager_id, "user_id": user_id}
            )
