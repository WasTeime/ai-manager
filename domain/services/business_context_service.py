"""Доменный сервис сбора контекста бизнеса (для админ-страницы «Контекст компании»).

Анализирует текущий профиль компании и базу знаний, подсказывает пробелы и ведёт
диалог с владельцем, предлагая черновики (Q&A и/или правки профиля) для подтверждения.
Работает только через интерфейсы домена (IAIProvider, IKnowledgeRepository,
IBusinessProfileRepository) — никаких знаний о БД/HTTP/aiogram.
"""

import json
import logging
import re

from domain.interfaces.repositories import (
    IAIProvider,
    IKnowledgeRepository,
    IBusinessProfileRepository,
)

logger = logging.getLogger(__name__)

# Поля профиля компании (свободные, все опциональны).
PROFILE_FIELDS = ("name", "industry", "description", "audience", "tone", "goal", "extra")

# Стандартные категории, по которым оцениваем полноту контекста.
_CATEGORIES = (
    "о компании (кто вы, чем занимаетесь)",
    "продукты/услуги и их содержание",
    "цены и условия оплаты",
    "расписание / часы работы",
    "контакты и как связаться",
    "как записаться / оформить заявку",
    "политики (возврат, перенос, гарантии)",
    "частые вопросы клиентов",
)

# Блок ```json ... ``` (или просто ``` ... ```) с черновиками, который модель прикладывает к ответу.
_JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)

# Строка маркированного/нумерованного списка — фолбэк для вытаскивания вариантов ответа.
_LIST_LINE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.*\S)\s*$")


class BusinessContextService:
    """Анализ контекста бизнеса и диалог по его сбору."""

    def __init__(
        self,
        ai_provider: IAIProvider,
        knowledge_repo: IKnowledgeRepository,
        profile_repo: IBusinessProfileRepository,
    ):
        self.ai = ai_provider
        self.knowledge_repo = knowledge_repo
        self.profile_repo = profile_repo

    async def analyze(self) -> str:
        """Отчёт (markdown): что в контексте уже есть, чего не хватает, какие вопросы задать."""
        profile_text = self._profile_text(await self.profile_repo.get_profile())
        knowledge = await self._knowledge_summary()
        categories = "\n".join(f"- {c}" for c in _CATEGORIES)

        system = (
            "Ты — консультант, помогающий владельцу бизнеса наполнить контекст для его "
            "AI-ассистента поддержки клиентов. У тебя есть профиль компании и список вопросов, "
            "уже покрытых базой знаний. Оцени полноту контекста по стандартным категориям и "
            "укажи пробелы.\n\n"
            f"ПРОФИЛЬ КОМПАНИИ:\n{profile_text}\n\n"
            f"ВОПРОСЫ В БАЗЕ ЗНАНИЙ:\n{knowledge}\n\n"
            f"СТАНДАРТНЫЕ КАТЕГОРИИ:\n{categories}\n\n"
            "Дай ответ на русском в формате markdown с тремя разделами:\n"
            "1. **Что уже закрыто** — категории с достаточным покрытием.\n"
            "2. **Чего не хватает** — пустые или тонкие категории.\n"
            "3. **Что спросить дальше** — 3–5 конкретных вопросов владельцу для заполнения пробелов.\n"
            "Будь конкретен и краток, не выдумывай фактов о компании."
        )
        return await self.ai.chat(
            [{"role": "system", "content": system},
             {"role": "user", "content": "Проанализируй контекст и перечисли пробелы."}],
            max_tokens=900,
            temperature=0.3,
        )

    async def chat(self, messages: list[dict], analysis: str | None = None) -> dict:
        """Диалог по сбору контекста.

        Принимает историю [{role, content}, ...] (user/assistant). `analysis` —
        результат последнего `analyze()` (что уже закрыто и каких знаний не хватает):
        если передан, модель опирается на него и спрашивает про незакрытые категории.
        Возвращает {"reply": текст, "drafts": {"qa": [...], "profile": {...}},
        "options": [...]}. Черновики и варианты ответа модель прикладывает
        машиночитаемым json-блоком — парсим его лениво.
        """
        profile_text = self._profile_text(await self.profile_repo.get_profile())
        knowledge = await self._knowledge_summary()
        fields = ", ".join(PROFILE_FIELDS)

        analysis_block = (
            "РЕЗУЛЬТАТ АНАЛИЗА ТЕКУЩЕЙ БАЗЫ (что уже закрыто и каких знаний не хватает — "
            "веди разговор от этих пробелов):\n"
            f"{analysis.strip()}\n\n"
            if analysis and analysis.strip()
            else ""
        )

        system = (
            "Ты — консультант по онбордингу. Твоя задача — помочь владельцу бизнеса "
            "собрать контекст для его AI-ассистента поддержки клиентов. Веди диалог на "
            "русском: задавай по ОДНОМУ уместному вопросу за раз, опираясь на пробелы в контексте. "
            "Не выдумывай факты о компании — узнавай их у собеседника.\n"
            "ТОН: коротко и по делу, без воды. НЕ благодари за каждое сообщение, не рассыпайся в "
            "комплиментах и не объясняй собеседнику, какой он молодец. Без вводных «Отлично!», "
            "«Спасибо за информацию!», «Прекрасный выбор!». Не пересказывай и не подводи длинных "
            "итогов того, что уже собрано, — сразу следующий вопрос. Максимум 1–3 коротких "
            "предложения в ответе.\n\n"
            f"ТЕКУЩИЙ ПРОФИЛЬ КОМПАНИИ:\n{profile_text}\n\n"
            f"УЖЕ ЕСТЬ В БАЗЕ ЗНАНИЙ (вопросы):\n{knowledge}\n\n"
            f"{analysis_block}"
            "Если нужно, добавь В САМОМ КОНЦЕ ответа служебный json-блок:\n"
            "```json\n"
            '{"qa": [{"question": "...", "answer": "..."}], "profile": {"<поле>": "<значение>"}, '
            '"options": ["вариант ответа", "..."]}\n'
            "```\n"
            f"Допустимые поля профиля: {fields}. Все три ключа (qa, profile, options) опциональны; "
            "если добавлять нечего — не пиши блок. В qa клади факты для базы знаний (вопрос "
            "клиента + ответ) — только когда собеседник сообщил конкретный факт; в profile — "
            "общие сведения о компании/тоне/аудитории.\n"
            "ВАЖНО про options: задавая вопрос, СРАЗУ (по своей инициативе, не дожидаясь просьбы) "
            "прилагай к нему типовые варианты ответа в options — почти к каждому вопросу, у "
            "которого есть предсказуемые ответы. Варианты: 2–6 штук, КОРОТКИЕ подписи до 6 слов, "
            "без нумерации и без **. НЕ дублируй их списком в самом тексте — в тексте оставь лишь "
            "сам вопрос. Собеседник может отметить СРАЗУ НЕСКОЛЬКО вариантов и/или дописать свой "
            "текст, поэтому делай варианты самостоятельными пунктами, которые можно комбинировать.\n"
            "Сам текст ответа собеседнику пиши до блока, по-человечески."
        )

        # последние сообщения истории — не тянем весь диалог
        full_messages = [{"role": "system", "content": system}] + self._sanitize(messages)[-16:]
        raw = await self.ai.chat(full_messages, max_tokens=1200, temperature=0.5)
        reply, drafts, options = self._extract_drafts(raw)
        # Фолбэк: модель часто выводит варианты списком в тексте вместо options —
        # вытаскиваем их в чипы и убираем список из текста.
        if not options:
            reply, options = self._extract_list_options(reply)
        return {"reply": reply, "drafts": drafts, "options": options}

    async def question_variants(self, question: str, answer: str, n: int = 3) -> list[str]:
        """Генерирует альтернативные формулировки вопроса (для лучшего RAG-поиска).

        Те же по смыслу вопросы, но другими словами — чтобы бот находил ответ при
        разных формулировках клиента. Возвращает список (без исходного вопроса).
        """
        question = (question or "").strip()
        if not question:
            return []
        system = (
            "Ты помогаешь наполнить базу знаний AI-ассистента. По данной паре «вопрос клиента — "
            f"ответ» придумай {n} АЛЬТЕРНАТИВНЫХ формулировок этого же вопроса другими словами "
            "(синонимы, разговорные варианты, короткая и развёрнутая форма) — чтобы поиск находил "
            "ответ при любой формулировке. Сохрани смысл, не добавляй новых фактов. Выведи ТОЛЬКО "
            "сами формулировки, по одной на строке, без нумерации и кавычек."
        )
        user = f"Вопрос: {question}\nОтвет: {answer}"
        try:
            raw = await self.ai.chat(
                [{"role": "system", "content": system}, {"role": "user", "content": user}],
                max_tokens=250,
                temperature=0.6,
            )
        except Exception:
            logger.exception("Не удалось сгенерировать варианты формулировок")
            return []
        seen, variants = {question.lower()}, []
        for line in (raw or "").split("\n"):
            v = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip().strip('"').strip()
            if v and v.lower() not in seen:
                seen.add(v.lower())
                variants.append(v)
        return variants[:n]

    # ---- helpers ----

    @staticmethod
    def _sanitize(messages: list[dict]) -> list[dict]:
        """Оставляет только корректные user/assistant-сообщения с текстом."""
        out = []
        for m in messages or []:
            role = m.get("role")
            content = (m.get("content") or "").strip()
            if role in ("user", "assistant") and content:
                out.append({"role": role, "content": content})
        return out

    @staticmethod
    def _profile_text(profile: dict) -> str:
        if not profile:
            return "(профиль ещё не заполнен)"
        lines = [f"- {k}: {v}" for k, v in profile.items() if str(v).strip()]
        return "\n".join(lines) if lines else "(профиль ещё не заполнен)"

    async def _knowledge_summary(self, limit: int = 300) -> str:
        items = await self.knowledge_repo.get_all_qa(limit=limit)
        questions = [str(it.get("question", "")).strip() for it in items]
        questions = [q for q in questions if q]
        if not questions:
            return "(база знаний пуста)"
        return "\n".join(f"- {q}" for q in questions)

    @staticmethod
    def _extract_list_options(reply: str) -> tuple[str, list[str]]:
        """Фолбэк: вытащить пункты списка из текста ответа как варианты (чипы).

        Срабатывает, когда модель перечислила варианты списком вместо options-блока.
        Возвращает (текст без строк списка, варианты). Применяем только если пунктов ≥ 2.
        """
        options, kept = [], []
        for line in (reply or "").split("\n"):
            m = _LIST_LINE.match(line)
            if m:
                item = m.group(1).replace("**", "").strip().rstrip(".").strip()
                if item:
                    options.append(item)
            else:
                kept.append(line)
        if len(options) < 2:
            return (reply or "").strip(), []
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
        return text, options[:8]

    @staticmethod
    def _strip_unclosed_block(text: str) -> str:
        """Убирает обрезанный (незакрытый) служебный блок, чтобы сырой json не попал в чат.

        Если ответ модели оборвался на ```json {... без закрывающего ``` — отрезаем
        всё от первого ограждения.
        """
        fence = (text or "").find("```")
        return (text[:fence] if fence != -1 else (text or "")).strip()

    @staticmethod
    def _extract_drafts(text: str) -> tuple[str, dict, list[str]]:
        empty = {"qa": [], "profile": {}}
        match = _JSON_BLOCK.search(text or "")
        if not match:
            return BusinessContextService._strip_unclosed_block(text), empty, []
        reply = (text[:match.start()] + text[match.end():]).strip()
        try:
            data = json.loads(match.group(1))
        except (json.JSONDecodeError, ValueError):
            return BusinessContextService._strip_unclosed_block(text), empty, []

        qa_raw = data.get("qa") or []
        qa = [
            {"question": str(i.get("question", "")).strip(), "answer": str(i.get("answer", "")).strip()}
            for i in qa_raw
            if isinstance(i, dict) and str(i.get("question", "")).strip() and str(i.get("answer", "")).strip()
        ]
        profile_raw = data.get("profile") or {}
        profile = (
            {k: str(v).strip() for k, v in profile_raw.items() if k in PROFILE_FIELDS and str(v).strip()}
            if isinstance(profile_raw, dict) else {}
        )
        options_raw = data.get("options") or []
        options = (
            [str(o).strip() for o in options_raw if str(o).strip()]
            if isinstance(options_raw, list) else []
        )
        return reply, {"qa": qa, "profile": profile}, options
