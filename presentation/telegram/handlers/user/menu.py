import logging
from aiogram import F
from aiogram.types import Message

from presentation.telegram.texts import UserTexts
from presentation.telegram.handlers.user.router import router

logger = logging.getLogger(__name__)


@router.message(F.text == "📚 Наши курсы")
async def show_courses(message: Message):
    logger.info("Кнопка 'Наши курсы'", extra={"user_id": message.from_user.id})
    await message.answer(UserTexts.COURSES_TEXT)


@router.message(F.text == "💰 Цены")
async def show_prices(message: Message):
    logger.info("Кнопка 'Цены'", extra={"user_id": message.from_user.id})
    await message.answer(UserTexts.PRICES_TEXT)


@router.message(F.text == "📅 Расписание")
async def show_schedule(message: Message):
    logger.info("Кнопка 'Расписание'", extra={"user_id": message.from_user.id})
    await message.answer(UserTexts.SCHEDULE_TEXT)


@router.message(F.text == "📞 Контакты")
async def show_contacts(message: Message):
    logger.info("Кнопка 'Контакты'", extra={"user_id": message.from_user.id})
    await message.answer(UserTexts.CONTACTS_TEXT)