import logging
from aiogram import F
from aiogram.types import Message
from aiogram.fsm.context import FSMContext

import re

from presentation.telegram.states import UserLeadStates
from presentation.telegram.handlers.user.router import router, get_lead_service
from presentation.telegram.handlers.notifications.lead import notify_managers_about_lead
from presentation.telegram.keyboards.user_keyboards import get_main_menu, get_cancel_menu, get_phone_menu

logger = logging.getLogger(__name__)


@router.message(F.text == "📝 Записаться на пробное")
async def start_lead_flow(message: Message, state: FSMContext):
    user = message.from_user
    logger.info("Старт оформления заявки", extra={"user_id": user.id, "username": user.username})

    await state.set_state(UserLeadStates.waiting_for_parent_name)
    await message.answer(
        "Отлично! Давайте оформим заявку на пробное занятие.\n\n"
        "Для начала, как к вам можно обращаться (имя родителя)?",
        reply_markup=get_cancel_menu()
    )


@router.message(F.text == "❌ Отменить запись")
async def cancel_lead_flow(message: Message, state: FSMContext):
    if await state.get_state() is None:
        return

    await state.clear()
    logger.info("Пользователь отменил заявку", extra={"user_id": message.from_user.id})

    await message.answer(
        "Запись отменена. Если передумаете — всегда можно записаться снова 🙂",
        reply_markup=get_main_menu()
    )


@router.message(UserLeadStates.waiting_for_parent_name)
async def lead_parent_name(message: Message, state: FSMContext):
    await state.update_data(parent_name=message.text.strip())
    await state.set_state(UserLeadStates.waiting_for_child_name)
    await message.answer("Как зовут ребёнка?", reply_markup=get_cancel_menu())


@router.message(UserLeadStates.waiting_for_child_name)
async def lead_child_name(message: Message, state: FSMContext):
    await state.update_data(child_name=message.text.strip())
    await state.set_state(UserLeadStates.waiting_for_child_age)
    await message.answer("Сколько лет ребёнку?", reply_markup=get_cancel_menu())


@router.message(UserLeadStates.waiting_for_child_age)
async def lead_child_age(message: Message, state: FSMContext):
    age = _parse_age(message.text.strip())

    if age is None or not (4 <= age <= 18):
        await message.answer(
            "Возраст ребёнка должен быть от 4 до 18 лет.\n"
            "Пожалуйста, укажите именно возраст (например: 9).",
            reply_markup=get_cancel_menu()
        )
        return

    await state.update_data(child_age=str(age))
    await state.set_state(UserLeadStates.waiting_for_time)
    await message.answer(
        "Когда вам удобнее заниматься? Например: «будни вечером» или «суббота 12:00».",
        reply_markup=get_cancel_menu()
    )


@router.message(UserLeadStates.waiting_for_time)
async def lead_time(message: Message, state: FSMContext):
    await state.update_data(time=message.text.strip())
    await state.set_state(UserLeadStates.waiting_for_phone)
    await message.answer(
        "Оставьте, пожалуйста, номер мобильного телефона — так менеджер свяжется с вами быстрее.\n"
        "Можно нажать «📱 Поделиться номером», ввести его вручную или пропустить этот шаг.",
        reply_markup=get_phone_menu()
    )


@router.message(UserLeadStates.waiting_for_phone, F.contact)
async def lead_phone_contact(message: Message, state: FSMContext):
    """Пользователь поделился контактом через кнопку Telegram."""
    await _finish_lead(message, state, message.contact.phone_number)


@router.message(UserLeadStates.waiting_for_phone, F.text)
async def lead_phone_text(message: Message, state: FSMContext):
    text = message.text.strip()

    if text == "⏭ Пропустить":
        await _finish_lead(message, state, None)
        return

    phone = _normalize_phone(text)
    if phone is None:
        await message.answer(
            "Не похоже на номер телефона. Введите номер в формате +7XXXXXXXXXX,\n"
            "нажмите «📱 Поделиться номером» или «⏭ Пропустить».",
            reply_markup=get_phone_menu()
        )
        return

    await _finish_lead(message, state, phone)


async def _finish_lead(message: Message, state: FSMContext, phone: str | None):
    """Финализирует заявку: сохраняет, уведомляет менеджеров, очищает состояние."""
    user = message.from_user
    data = await state.get_data()

    lead_data = {
        "родитель": data.get("parent_name") or user.full_name,
        "имя": data.get("child_name"),
        "возраст": data.get("child_age"),
        "время": data.get("time"),
        "телефон": phone or "не указан",
    }

    await get_lead_service().register_lead(
        user_id=user.id,
        username=user.username or user.full_name,
        lead_data=lead_data,
    )

    await notify_managers_about_lead(
        bot=message.bot,
        user_id=user.id,
        username=user.username,
        lead_data=lead_data,
    )

    logger.info("Заявка оформлена", extra={"user_id": user.id, "lead_data": lead_data})

    await state.clear()
    await message.answer(
        "Спасибо! Мы получили вашу заявку на пробное занятие.\n"
        "Администратор свяжется с вами в ближайшее время.",
        reply_markup=get_main_menu()
    )


def _parse_age(age_str: str) -> int | None:
    try:
        return int("".join(ch for ch in age_str if ch.isdigit()))
    except ValueError:
        return None


def _normalize_phone(text: str) -> str | None:
    """Проверяет и нормализует номер телефона. Возвращает None, если не похоже на номер."""
    cleaned = re.sub(r"[\s\-()]", "", text)
    if not re.fullmatch(r"\+?\d{10,15}", cleaned):
        return None
    return cleaned