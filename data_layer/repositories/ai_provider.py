import httpx
from typing import Tuple, List, Dict
import logging

from domain.interfaces.repositories import IAIProvider


logger = logging.getLogger(__name__)


class AIProvider(IAIProvider):
    OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model

    async def _post(self, payload: dict) -> dict:
        """POST в OpenRouter; бросает httpx.HTTPStatusError при не-2xx. Возвращает JSON."""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(self.OPENROUTER_BASE_URL, headers=headers, json=payload)
            response.raise_for_status()
            return response.json()

    async def generate_response(self, user_question: str, system_context: str) -> Tuple[str, float]:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_context},
                {"role": "user", "content": user_question + "\n\nОтвечай только на русском и только по контексту!"}
            ],
            "max_tokens": 250,
            "temperature": 0.15,
        }

        try:
            logger.debug(
                "Отправка запроса в OpenRouter",
                extra={
                    "model": self.model,
                    "question_preview": user_question[:200],
                }
            )

            data = await self._post(payload)

            answer = data["choices"][0]["message"]["content"].strip()

            # Пытаемся извлечь степень уверенности из logprobs (если модель поддерживает)
            confidence = self._extract_confidence(data)

            logger.debug(
                "Успешный ответ от OpenRouter",
                extra={
                    "model": self.model,
                    "confidence": confidence,
                }
            )

            return answer, confidence

        except httpx.HTTPStatusError as e:
            logger.error(
                "HTTP ошибка OpenRouter",
                extra={
                    "status_code": e.response.status_code,
                    "response_text": e.response.text,
                }
            )
            if e.response.status_code == 429:
                return "Превышен лимит запросов. Пожалуйста, повторите через несколько секунд.", 0.0
            if e.response.status_code == 401:
                return "Ошибка авторизации. Проверьте AI_API_KEY.", 0.0
            return "Не удалось получить ответ от ИИ.", 0.0

        except httpx.TimeoutException:
            logger.error("Таймаут запроса к OpenRouter")
            return "Модель не отвечает. Пожалуйста, повторите запрос.", 0.0

        except Exception as e:
            logger.exception("Непредвиденная ошибка при обращении к OpenRouter")
            return "Не удалось получить ответ от ИИ.", 0.0

    async def chat(self, messages: List[Dict], max_tokens: int = 800, temperature: float = 0.4) -> str:
        """Многоходовой чат для админ-сценариев (анализ контекста, сбор профиля).

        В отличие от generate_response — без эвристики уверенности и с бОльшим лимитом
        токенов. При ошибке возвращает дружелюбный текст (не пробрасывает исключение).
        """
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        try:
            data = await self._post(payload)
            return data["choices"][0]["message"]["content"].strip()
        except httpx.HTTPStatusError as e:
            logger.error(
                "HTTP ошибка OpenRouter (chat)",
                extra={"status_code": e.response.status_code, "response_text": e.response.text},
            )
            if e.response.status_code == 429:
                return "Превышен лимит запросов. Повторите через несколько секунд."
            if e.response.status_code == 401:
                return "Ошибка авторизации. Проверьте AI_API_KEY."
            return "Не удалось получить ответ от ИИ."
        except httpx.TimeoutException:
            logger.error("Таймаут запроса к OpenRouter (chat)")
            return "Модель не отвечает. Пожалуйста, повторите запрос."
        except Exception:
            logger.exception("Непредвиденная ошибка при обращении к OpenRouter (chat)")
            return "Не удалось получить ответ от ИИ."

    def _extract_confidence(self, data: dict) -> float:
        """
        Пытается извлечь уверенность из ответа.
        OpenRouter / большинство моделей не возвращают logprobs по умолчанию,
        поэтому используем простую эвристику на основе finish_reason.
        """
        try:
            finish_reason = data["choices"][0].get("finish_reason", "")
            if finish_reason == "stop":
                return 1.0
            elif finish_reason == "length":
                # Ответ обрезан — снижаем уверенность
                return 0.7
            return 0.8
        except Exception:
            return 1.0


if __name__ == '__main__':
    # Тестирование
    import asyncio
    from config import settings


    async def test():
        provider = AIProvider(
            api_key=settings.openai_api_key,
            model=settings.ai_model
        )

        context = """
        Q: Сколько стоит обучение?
        A: Обучение стоит 6000₽ в месяц за 8 занятий

        Q: С какого возраста принимаете?
        A: Принимаем детей с 6 лет
        """

        answer, confidence = await provider.generate_response(
            "Какие у вас цены?",
            context
        )

        print(f"Ответ: {answer}")
        print(f"Уверенность: {confidence}")

    asyncio.run(test())