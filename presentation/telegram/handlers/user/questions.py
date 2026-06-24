import logging
import re
from difflib import SequenceMatcher
from aiogram import F, Bot
from aiogram.filters import StateFilter
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message

from config import settings
from domain.entities.question import Question
from presentation.telegram.errors import BotErrors
from presentation.telegram.texts import UserTexts
from presentation.telegram.handlers.user.router import router, get_question_service, get_escalation_service, get_dialog_service
from presentation.telegram.handlers.notifications.escalation import notify_managers_about_escalation

logger = logging.getLogger(__name__)

# Порог схожести и минимальная длина для анти-повтора (см. _is_repeat_of_previous).
_REPEAT_SIMILARITY = 0.85
_REPEAT_MIN_LEN = 50


def _normalize(text: str) -> str:
    """Приводит текст к виду для сравнения: нижний регистр, без пунктуации, один пробел."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text.lower())).strip()


def _is_repeat_of_previous(answer_text: str, history: list[dict]) -> bool:
    """True, если ответ почти дублирует какой-либо прошлый ответ бота из истории.

    Модель (qwen) не всегда соблюдает промпт-правило «не повторяйся» и перефразирует
    прежний ответ вместо нового факта/эскалации (зацикливание на рекомендации, оплате,
    расписании). Это детерминированная страховка: содержательный (длинный) ответ,
    совпадающий с прошлым, не отправляем повторно — лучше эскалировать менеджеру.
    Короткие реплики (приветствия, «спасибо») не трогаем — их повтор нормален.
    """
    norm_answer = _normalize(answer_text)
    if len(norm_answer) < _REPEAT_MIN_LEN:
        return False
    for msg in history:
        if msg.get("role") != "assistant":
            continue
        prev = _normalize(msg.get("content", ""))
        if prev and SequenceMatcher(None, norm_answer, prev).ratio() >= _REPEAT_SIMILARITY:
            return True
    return False


_BUTTON_TEXTS = {"📚 Наши курсы", "💰 Цены", "📅 Расписание", "📞 Контакты", "📝 Записаться на пробное"}

_STATIC_REPLIES = [
    (["что за школа", "что вы за школа", "кто вы", "расскажи о школе"], UserTexts.ABOUT_SCHOOL_TEXT),
    (["какие курсы", "какие направления", "что за курсы"], UserTexts.COURSES_TEXT),
    (["расписание", "когда занятия", "во сколько занятия", "какие дни"], UserTexts.SCHEDULE_TEXT),
    # Запись на пробное — у бота есть кнопка с FSM-анкетой, направляем на неё,
    # а не даём ИИ выдумывать («оставьте номер телефона»).
    (["записаться на пробное", "как записаться", "запишите на пробное",
      "хочу на пробное", "как попасть на пробное"], UserTexts.HOW_TO_TRIAL_TEXT),
    # Цены намеренно НЕ перехватываем шаблоном: вопрос про стоимость может быть
    # привязан к конкретному курсу — пусть отвечает RAG с учётом контекста.
    # Общий прайс по-прежнему доступен кнопкой «💰 Цены» (menu.py).
]

# StateFilter(None): обрабатываем только «свободные» сообщения. Если пользователь/менеджер
# внутри FSM-диалога (ответ менеджера на эскалацию, анкета заявки) — не перехватываем,
# чтобы сообщение дошло до нужного state-handler'а в своём роутере.
@router.message(F.text & ~F.text.startswith("/"), StateFilter(None))
async def handle_any_question(message: Message):
    user_question = message.text.strip()

    if user_question in _BUTTON_TEXTS:
        return

    lower_q = user_question.lower()

    # Шаблонные ответы без ИИ
    for keywords, reply_text in _STATIC_REPLIES:
        if any(phrase in lower_q for phrase in keywords):
            await message.answer(reply_text)
            return

    # Всё остальное — через ИИ
    await _ask_and_respond(message, user_question)


async def _ask_and_respond(message: Message, question_text: str):
    user_id = message.from_user.id
    display_name = message.from_user.username or message.from_user.full_name
    question = Question(text=question_text, user_id=user_id, username=display_name)
    dialog_svc = get_dialog_service()
    history = dialog_svc.get_history(user_id)

    logger.info("Вопрос пользователя", extra={"user_id": user_id, "question": question_text})

    processing_msg = await message.answer("🤔 Думаю...")

    question_service = get_question_service()

    async def drop_status():
        """Удаляет статус-сообщение «Думаю…», не падая, если оно уже удалено."""
        try:
            await processing_msg.delete()
        except TelegramBadRequest:
            pass

    try:
        answer = await question_service.process_question(question, dialog_history=history)
        await drop_status()

        # Отвечаем сами только при уверенности, непустом тексте И если это не повтор
        # прошлого ответа (иначе пользователь получает по кругу одно и то же); иначе — к менеджеру.
        confident = answer.confidence >= settings.confidence_threshold and answer.text.strip()
        if confident and _is_repeat_of_previous(answer.text, history):
            logger.info("Ответ дублирует предыдущий → эскалация", extra={"user_id": user_id})
            await _handle_escalation(message, question)
        elif confident:
            await message.answer(answer.text)
            dialog_svc.update_history(user_id, question_text, answer.text)
            logger.info("Ответ отправлен", extra={"user_id": user_id, "confidence": answer.confidence})
        else:
            await _handle_escalation(message, question)

    except Exception:
        await drop_status()
        await message.answer(BotErrors.QUESTION_PROCESSING_FAILED)
        logger.exception("Ошибка при обработке вопроса", extra={"user_id": user_id})


async def _handle_escalation(message: Message, question: Question):
    bot: Bot = message.bot
    escalation_service = get_escalation_service()

    escalation_id = await escalation_service.escalate(
        user_id=question.user_id,
        username=message.from_user.username,
        question=question.text,
    )

    logger.info("Эскалация", extra={"escalation_id": escalation_id, "user_id": question.user_id})

    await message.answer(BotErrors.QUESTION_PROCESSING_FAILED)

    await notify_managers_about_escalation(
        bot=bot,
        escalation_id=escalation_id,
        user_id=question.user_id,
        username=message.from_user.username or message.from_user.first_name,
        question=question.text,
    )
