import logging
from aiogram import F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

from presentation.dispatch import deliver
from presentation.telegram.errors import BotErrors
from presentation.telegram.states import ManagerAnswerStates
from presentation.telegram.handlers.manager.router import router, get_escalation_service, get_learning_service

logger = logging.getLogger(__name__)


@router.callback_query(F.data.startswith("learn_"))
async def handle_learn_callback(callback: CallbackQuery, state: FSMContext):
    """Менеджер нажал 'Добавить ответ в базу'"""
    escalation_id = int(callback.data.split("_")[1])

    escalation = await get_escalation_service().get_escalation_by_id(escalation_id)
    if not escalation:
        await callback.answer(BotErrors.ESCALATION_NOT_FOUND, show_alert=True)
        return

    await state.update_data(escalation_id=escalation_id)
    await state.set_state(ManagerAnswerStates.waiting_for_answer)

    await callback.message.answer(
        f"📝 Вопрос пользователя:\n<i>{escalation['question']}</i>\n\n"
        f"Напишите ответ который нужно добавить в базу знаний:",
        parse_mode="HTML"
    )
    await callback.answer()

    logger.info(
        "Менеджер начал добавление ответа в базу",
        extra={"manager_id": callback.from_user.id, "escalation_id": escalation_id}
    )


@router.message(ManagerAnswerStates.waiting_for_answer)
async def process_manager_answer(message: Message, state: FSMContext):
    """Сохраняет ответ менеджера в базу знаний и закрывает эскалацию"""
    manager_answer = message.text.strip()

    if not manager_answer:
        await message.answer(BotErrors.MANAGER_ANSWER_EMPTY)
        return

    data = await state.get_data()
    escalation_id = data['escalation_id']

    escalation = await get_escalation_service().get_escalation_by_id(escalation_id)
    if not escalation:
        await message.answer(BotErrors.ESCALATION_NOT_FOUND_DOT)
        await state.clear()
        return

    # 1. Добавляем в базу знаний
    await get_learning_service().learn_from_manager(
        question=escalation['question'],
        answer=manager_answer,
    )

    # 2. Закрываем эскалацию (имя менеджера — для сводки в админ-панели)
    u = message.from_user
    manager_name = f"{u.first_name or ''} {u.last_name or ''}".strip() or (f"@{u.username}" if u.username else None)
    await get_escalation_service().resolve_escalation(
        escalation_id=escalation_id,
        manager_id=u.id,
        manager_answer=manager_answer,
        manager_name=manager_name,
    )

    await state.clear()

    # 3. Отправляем ответ пользователю в тот канал, из которого пришёл вопрос
    channel = escalation.get('channel') or 'telegram'
    delivered = await deliver(channel, escalation['user_id'], manager_answer)

    logger.info(
        "Ответ добавлен в базу, эскалация закрыта",
        extra={
            "manager_id": message.from_user.id,
            "escalation_id": escalation_id,
            "delivered": delivered,
        }
    )

    if delivered:
        await message.answer("✅ Ответ добавлен в базу знаний и отправлен пользователю")
    else:
        await message.answer(
            "✅ Ответ добавлен в базу знаний\n"
            "⚠️ Но не удалось отправить его пользователю (возможно, он заблокировал бота)"
        )
