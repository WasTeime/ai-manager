"""VK-адаптер: приём событий Callback API и ответы через VKClient.

Работает поверх тех же доменных сервисов, что и Telegram (см. dependencies.py).
Логика обработки вопроса повторяет пользовательский поток Telegram: RAG-ответ
при уверенности, иначе — эскалация менеджеру с доставкой его ответа обратно в VK.
"""

import logging

from fastapi import APIRouter, BackgroundTasks, Depends
from fastapi.responses import PlainTextResponse

from config import settings
from domain.entities.question import Question
from presentation.dispatch import deliver, notify_managers, register_sender
from presentation.web.dependencies import get_services
from presentation.web.vk.vk_client import VKClient

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/vk", tags=["vk"])

# Клиент отправки создаётся, только если задан токен группы. Регистрируем его
# как отправителя канала «vk», чтобы ответ менеджера доставлялся обратно в VK.
_vk_client: VKClient | None = None
if settings.vk_token:
    _vk_client = VKClient(settings.vk_token, settings.vk_api_version)
    register_sender("vk", _vk_client.send_message)


@router.post("/callback")
async def vk_callback(body: dict, background: BackgroundTasks, services: dict = Depends(get_services)):
    """Единая точка Callback API ВКонтакте."""
    # Подтверждение адреса сервера при настройке Callback API.
    if body.get("type") == "confirmation":
        return PlainTextResponse(settings.vk_confirm_string or "")

    # Проверка секрета (если задан) — отбрасываем чужие запросы.
    if settings.vk_secret and body.get("secret") != settings.vk_secret:
        logger.warning("VK-запрос с неверным секретом отклонён")
        return PlainTextResponse("ok")

    if body.get("type") == "message_new":
        message = body.get("object", {}).get("message", {})
        user_id = message.get("from_id")
        text = (message.get("text") or "").strip()
        if user_id and text:
            # Отвечаем VK «ok» сразу, обработку (с вызовом LLM) — в фоне,
            # чтобы не упереться в таймаут Callback API.
            background.add_task(_process_vk_message, services, int(user_id), text)

    return PlainTextResponse("ok")


async def _process_vk_message(services: dict, user_id: int, text: str) -> None:
    """Обрабатывает входящее VK-сообщение: ответ бота либо эскалация."""
    dialog_service = services["dialog_service"]
    question_service = services["question_service"]
    escalation_service = services["escalation_service"]

    history = dialog_service.get_history(user_id)
    question = Question(text=text, user_id=user_id, username=str(user_id))

    try:
        answer = await question_service.process_question(question, dialog_history=history)
    except Exception:
        logger.exception("Ошибка обработки VK-вопроса", extra={"user_id": user_id})
        return

    confident = answer.confidence >= settings.confidence_threshold and answer.text.strip()
    if confident:
        await deliver("vk", user_id, answer.text)
        dialog_service.update_history(user_id, text, answer.text)
        logger.info("VK: ответ отправлен", extra={"user_id": user_id, "confidence": answer.confidence})
        return

    # Эскалация: создаём запись с каналом vk и уведомляем менеджеров (в Telegram).
    escalation_id = await escalation_service.escalate(
        user_id=user_id, username=str(user_id), question=text, channel="vk",
    )
    await notify_managers(escalation_id, user_id, str(user_id), text, "vk")
    await deliver(
        "vk", user_id,
        "Передал ваш вопрос менеджеру — он скоро ответит здесь, в этом диалоге.",
    )
    logger.info("VK: эскалация", extra={"user_id": user_id, "escalation_id": escalation_id})
