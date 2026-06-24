"""HTTP-клиент для отправки сообщений в сообщество ВКонтакте."""

import logging
import random

import httpx

logger = logging.getLogger(__name__)

_API_URL = "https://api.vk.com/method/messages.send"


class VKClient:
    """Минимальный клиент VK API: отправка сообщения от имени сообщества."""

    def __init__(self, token: str, api_version: str = "5.199"):
        self.token = token
        self.api_version = api_version

    async def send_message(self, user_id: int, text: str) -> None:
        """Отправляет текстовое сообщение пользователю VK.

        random_id обязателен — защита VK от дублей сообщений.
        """
        params = {
            "access_token": self.token,
            "v": self.api_version,
            "user_id": user_id,
            "random_id": random.randint(1, 2_147_483_647),
            "message": text,
        }
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(_API_URL, data=params)
            data = response.json()

        if "error" in data:
            logger.error(
                "VK API вернул ошибку при отправке сообщения",
                extra={"user_id": user_id, "vk_error": data["error"]},
            )
            raise RuntimeError(f"VK API error: {data['error'].get('error_msg')}")
