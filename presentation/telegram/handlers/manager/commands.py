import logging
from datetime import datetime
from aiogram.filters import Command
from aiogram.types import Message

from presentation.telegram.handlers.manager.router import router, get_escalation_service, get_statistics_repo

_MONTHS = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]


def _fmt_date(value) -> str:
    """Форматирует дату в вид '08 июн 2026 22:53'."""
    if isinstance(value, str):
        for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                value = datetime.strptime(value, fmt)
                break
            except ValueError:
                continue
    if isinstance(value, datetime):
        return f"{value.day:02d} {_MONTHS[value.month - 1]} {value.year} {value.hour:02d}:{value.minute:02d}"
    return str(value)

logger = logging.getLogger(__name__)


@router.message(Command("stats"))
async def cmd_stats(message: Message, is_manager: bool):
    stats = await get_statistics_repo().get_statistics()

    logger.info("Запрошена статистика", extra={"manager_id": message.from_user.id, "stats": stats})

    await message.answer(
        "📊 Статистика бота\n\n"
        f"📨 Всего сообщений: {stats['total_messages']}\n"
        f"🤖 Ответов бота: {stats['bot_answers']} ({stats['bot_percentage']:.1f}%)\n"
        f"👨‍💼 Ответов менеджера: {stats['manager_answers']} ({stats['manager_percentage']:.1f}%)\n"
        f"⏳ На рассмотрении: {stats['pending_escalations']}\n\n"
        f"👥 Уникальных пользователей: {stats['unique_users']}"
    )


@router.message(Command("pending"))
async def cmd_pending(message: Message, is_manager: bool):
    pending = await get_escalation_service().get_pending_escalations()

    if not pending:
        await message.answer("✅ Нет вопросов ожидающих ответа!")
        return

    text = f"⏳ Вопросы на рассмотрении ({len(pending)}):\n\n"
    for esc in pending:
        text += (
            f"#{esc['id']} от @{esc['username']}\n"
            f"❓ Вопрос: {esc['question']}\n"
            f"🕐 Время: {_fmt_date(esc['created_at'])}\n\n"
        )

    await message.answer(text)
