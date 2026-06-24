from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

#TODO Прикрутить кнопки для просмотра статистики
# какие вопросы требуют ответа менеджера списком (появляется список из вопросов: нажимаешь на вопрос, появляется выбор не выходя из панели: посмотреть диалог с пользователем, ответить)
# базы вопросов и ответов текущей: просмотр, удаление, исправление(может переводить на web app, где будет удобнее править)

def get_escalation_keyboard(escalation_id: int, user_id: int) -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(
                text="💬 Открыть диалог",
                url=f"tg://user?id={user_id}"
            )
        ],
        [
            InlineKeyboardButton(
                text="✍️ Ответить клиенту",
                callback_data=f"learn_{escalation_id}"
            )
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)