import logging
from aiogram.filters import Command
from aiogram.types import Message

from presentation.telegram.keyboards.user_keyboards import get_main_menu
from presentation.telegram.texts import UserTexts
from presentation.telegram.handlers.user.router import router, get_dialog_service

logger = logging.getLogger(__name__)


@router.message(Command("start"))
async def cmd_start(message: Message):
    user = message.from_user
    get_dialog_service().clear_history(user.id)

    logger.info("Команда /start", extra={"user_id": user.id, "username": user.username})

    await message.answer(UserTexts.START_MESSAGE, reply_markup=get_main_menu())


@router.message(Command("restart"))
async def cmd_restart(message: Message):
    user = message.from_user
    get_dialog_service().clear_history(user.id)

    logger.info("Команда /restart", extra={"user_id": user.id, "username": user.username})

    await message.answer(
        "Я забыл нашу прошлую переписку. Можно начинать сначала 🙂",
        reply_markup=get_main_menu()
    )
