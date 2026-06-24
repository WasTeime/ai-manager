from aiogram.types import ReplyKeyboardMarkup, KeyboardButton


def get_main_menu() -> ReplyKeyboardMarkup:
    """Главное меню для пользователей."""
    keyboard = [
        [KeyboardButton(text="📚 Наши курсы")],
        [KeyboardButton(text="💰 Цены"), KeyboardButton(text="📅 Расписание")],
        [KeyboardButton(text="📞 Контакты"), KeyboardButton(text="📝 Записаться на пробное")],
    ]

    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
        input_field_placeholder="Выберите пункт меню или задайте вопрос"
    )

def get_cancel_menu() -> ReplyKeyboardMarkup:
    """Клавиатура с единственной кнопкой отмены — показывается во время заполнения заявки."""
    keyboard = [
        [KeyboardButton(text="❌ Отменить запись")],
    ]

    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
        input_field_placeholder="Введите ответ или отмените запись"
    )


def get_phone_menu() -> ReplyKeyboardMarkup:
    """Клавиатура шага телефона: поделиться номером, пропустить или отменить."""
    keyboard = [
        [KeyboardButton(text="📱 Поделиться номером", request_contact=True)],
        [KeyboardButton(text="⏭ Пропустить")],
        [KeyboardButton(text="❌ Отменить запись")],
    ]

    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
        input_field_placeholder="Введите номер, поделитесь или пропустите"
    )

