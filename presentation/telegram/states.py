from aiogram.fsm.state import State, StatesGroup


class ManagerAnswerStates(StatesGroup):
    """Состояния когда менеджер отвечает на вопрос"""
    waiting_for_answer = State()  # Ожидаем текст ответа от менеджера


class UserLeadStates(StatesGroup):
    """Состояния оформления заявки пользователем"""
    waiting_for_parent_name = State()
    waiting_for_child_name = State()
    waiting_for_child_age = State()
    waiting_for_time = State()
    waiting_for_phone = State()
