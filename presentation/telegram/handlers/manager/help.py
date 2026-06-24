
from aiogram import F
from aiogram.types import Message

from presentation.telegram.handlers.manager.router import router


@router.message(F.text)
async def manager_help(message: Message, is_manager: bool):
    await message.answer(
        "👨‍💼 Команды менеджера:\n\n"
        "/stats — Статистика бота\n"
        "/pending — Вопросы на рассмотрении\n\n"
    )