from domain.entities.question import Question
from domain.entities.answer import Answer
from domain.entities.enums import AnswerSource
from domain.interfaces.repositories import (
    IKnowledgeRepository,
    IMessageRepository,
    IAIProvider,
    IBusinessProfileRepository,
)
from domain.entities.message import Message
from config import settings
import logging

logger = logging.getLogger(__name__)


class QuestionService():
    """
    Сервис обработки вопросов
    """

    # Персона по умолчанию (fallback, пока профиль компании не заполнен).
    _DEFAULT_PERSONA = (
        "Ты — администратор-консультант детской онлайн-школы программирования «Soft Skills».\n"
        "Помогаешь родителю подобрать подходящий курс для ребёнка и, при его интересе, — записаться\n"
        "на бесплатное пробное занятие. Отвечаешь в чате: дружелюбно, по делу, без навязчивости."
    )

    def __init__(
            self,
            knowledge_repo: IKnowledgeRepository,
            message_repo: IMessageRepository,
            ai_provider: IAIProvider,
            profile_repo: IBusinessProfileRepository | None = None,
    ):
        self.knowledge_repo = knowledge_repo
        self.message_repo = message_repo
        self.ai_provider = ai_provider
        self.profile_repo = profile_repo

    async def _build_persona(self) -> str:
        """Персона бота из профиля компании; если профиль пуст — дефолтный текст Soft Skills."""
        profile = await self.profile_repo.get_profile() if self.profile_repo else {}
        if not profile or not (profile.get("name") or profile.get("industry") or profile.get("description")):
            return self._DEFAULT_PERSONA

        name = str(profile.get("name", "")).strip()
        industry = str(profile.get("industry", "")).strip()
        who = f"{industry} «{name}»".strip() if name else (industry or "компании")
        parts = [f"Ты — администратор-консультант {who}."]
        if str(profile.get("description", "")).strip():
            parts.append(str(profile["description"]).strip())
        if str(profile.get("audience", "")).strip():
            parts.append(f"Твоя аудитория: {str(profile['audience']).strip()}.")
        if str(profile.get("goal", "")).strip():
            parts.append(f"Твоя цель: {str(profile['goal']).strip()}.")
        tone = str(profile.get("tone", "")).strip() or "дружелюбно, по делу, без навязчивости"
        parts.append(f"Общайся {tone}.")
        return " ".join(parts)

    async def process_question(self, question: Question, dialog_history: list[dict] = None) -> Answer:
        """
        Главный метод обработки вопроса

        1. Поиск в ChromaDB
        2. Формирование контекста
        3. Генерация ответа через AI с учётом истории диалога
        4. Сохранение в БД
        """

        logger.info(
            "Начата обработка вопроса",
            extra={
                "user_id": question.user_id,
                "question_text": question.text,
            }
        )

        # Триггер эскалации: явный запрос на живого человека/менеджера.
        # Срабатывает немедленно, без обращения к RAG и модели (экономим вызов и время).
        # confidence=0.0 → handler передаёт диалог менеджеру.
        if self._wants_human(question.text):
            logger.info(
                "Явный запрос на менеджера → эскалация",
                extra={"user_id": question.user_id, "question_text": question.text},
            )
            answer = Answer(
                text="",
                confidence=0.0,
                source=AnswerSource.NO_KNOWLEDGE,
                related_questions=[],
                lead_data=None,
            )
            await self._persist_message(question, answer)
            return answer

        # 1. Ищем похожие вопросы в базе знаний.
        # Короткие продолжения («ему 7 лет», «а есть скидки») плохо ищутся сами по себе —
        # добавляем последнее сообщение пользователя из истории как контекст запроса,
        # чтобы RAG находил релевантную запись (напр. «курсы для детей 7 лет»).
        # Но только для коротких реплик: к самодостаточному вопросу («что научится и сколько
        # стоит») длинный префикс из истории добавляет шум и вытесняет нужную запись (напр.
        # про цену) из выборки. Поэтому склеиваем лишь когда сообщение короткое (≤4 слов).
        search_text = question.text
        if dialog_history and len(question.text.split()) <= 4:
            prev_user = [m["content"] for m in dialog_history if m.get("role") == "user"]
            if prev_user:
                search_text = f"{prev_user[-1]} {question.text}"

        search_results = await self.knowledge_repo.search_similar_qa(
            search_text,
            limit=settings.max_search_results
        )

        # Отсекаем нерелевантные результаты по distance: иначе модель «додумывает»
        # ответ из не относящегося к вопросу контекста (см. relevance_threshold в config).
        relevant_results = [
            r for r in (search_results or [])
            if r.get("distance") is None or r["distance"] <= settings.relevance_threshold
        ]

        logger.debug(
            "Результаты поиска в базе знаний",
            extra={
                "user_id": question.user_id,
                "question_text": question.text,
                "results_count": len(search_results) if search_results else 0,
                "relevant_count": len(relevant_results),
            }
        )

        search_results = relevant_results

        # 2. Формируем контекст из найденных документов
        context = ""
        if search_results:
            context_parts = []
            for idx, res in enumerate(search_results):
                q = res['metadata']['question']
                a = res['document']
                context_parts.append(f"Вопрос: {q}\nОтвет: {a}")

                if idx == 0:
                    logger.debug(
                        "Топ-результат поиска",
                        extra={
                            "user_id": question.user_id,
                            "question_text": question.text,
                            "top_question": q,
                            "distance": res.get("distance"),
                        }
                    )

            context = "\n\n".join(context_parts)

        # 3. Формируем историю диалога для промпта
        history_text = ""
        if dialog_history:
            history_lines = []
            for msg in dialog_history[-6:]:  # последние 6 сообщений (3 пары)
                role = "Клиент" if msg["role"] == "user" else "Бот"
                history_lines.append(f"{role}: {msg['content']}")
            history_text = "\n".join(history_lines)

            logger.debug(
                "История диалога собрана для промпта",
                extra={
                    "user_id": question.user_id,
                    "history_messages": len(dialog_history),
                }
            )

        # Понимаем, можно ли сейчас предлагать запись
        allow_lead = self._has_enrollment_intent(question.text, dialog_history)

        if allow_lead:
            lead_rules = """
6. СЛЕДУЮЩИЙ ШАГ: Клиент явно хочет оформить заявку, записаться или связаться
   ("хочу записаться", "давайте оформим", "как оставить заявку", "запишите меня" и т.п.) —
   помоги ему, опираясь СТРОГО на то, как это описано в базе знаний (что для этого нужно,
   порядок действий, контакты). Не выдумывай способы записи/связи и данные, которых в базе нет.
"""
        else:
            lead_rules = """
6. СЛЕДУЮЩИЙ ШАГ: Клиент пока НЕ просил оформлять заявку — не начинай её оформлять и не проси
   контактные данные. Можно ОДИН раз, в конце уместного ответа, мягко предложить следующий шаг
   (оставить заявку / записаться / связаться) — но только если о нём есть данные в базе.
   Не повторяй это предложение и не навязывай.
"""

        # 4. Генерируем ответ через AI
        # Личность и тон бота берём из профиля компании (заполняется владельцем в админке);
        # тело промпта нейтрально к типу бизнеса (white-label). Пока профиль пуст —
        # _build_persona() отдаёт дефолтный текст Soft Skills.
        persona = await self._build_persona()
        prompt = f"""
{persona}

ГЛАВНОЕ ПРАВИЛО: используй ТОЛЬКО факты из блока «БАЗА ЗНАНИЙ» ниже. Тебе строго ЗАПРЕЩЕНО
добавлять что-либо из собственных знаний: названия товаров, услуг, технологий, брендов, ссылки,
адреса сайтов, цены, примеры или портфолио работ, обещания прислать материалы — ничего,
чего нет дословно в базе. Если данных для ответа в базе нет — ты НЕ отвечаешь, а пишешь NO_ANSWER.

{'БАЗА ЗНАНИЙ:' + chr(10) + context if context else 'БАЗА ЗНАНИЙ: по этому вопросу данных нет.'}

{'ИСТОРИЯ ДИАЛОГА (для понимания контекста):' + chr(10) + history_text if history_text else ''}

ПЕРЕДАЧА МЕНЕДЖЕРУ: Если клиент выражает явное недовольство, жалобу, претензию или агрессию
(возмущён качеством или сервисом, обвиняет, грубит, угрожает уйти из-за плохого отношения) —
НЕ отвечай по существу и не оправдывайся, ответь ровно одним словом: NEED_MANAGER. Это сигнал
передать диалог живому менеджеру. ВАЖНО: обычные сомнения и возражения по цене или выбору
("дорого", "подумаю", "не уверен, подходит ли") — это НЕ недовольство, на них отвечай по
правилам ниже, а НЕ передавай менеджеру.

КАК ОТВЕЧАТЬ:
1. Если в БАЗЕ ЗНАНИЙ есть прямой ответ на вопрос — ответь кратко (2–4 предложения), своими
   словами, строго по фактам из базы.

2. Если это приветствие, благодарность или короткая реплика ("привет", "спасибо", "ок") —
   ответь дружелюбно одной фразой, ничего не выдумывая.

3. Если вопрос требует конкретики, которой НЕТ дословно в базе (примеры/портфолио работ,
   скриншоты, ссылки, материалы, наличие конкретной услуги или товара, точные числа — суммы,
   сроки, количество, размеры — конкретные условия оплаты/рассрочки/возврата и т.п.) —
   НЕ выдумывай и не отвечай из общих знаний. Даже если общая тема в базе есть, но точного
   ответа на заданный вопрос в ней нет — это тоже повод ответить ровно одним словом: NO_ANSWER
   ВАЖНО: это про факты, которых в базе НЕТ. Если нужное число/сумма/срок В БАЗЕ ЕСТЬ —
   обязательно приведи его в ответе, это НЕ повод для NO_ANSWER. На вопрос «сколько стоит»
   отвечай ценой из базы, а не только условиями оплаты. NO_ANSWER — лишь когда самого факта в
   базе действительно нет.

4. Учитывай историю диалога. ЗАПРЕЩЕНО отправлять ответ, который повторяет или перефразирует
   то, что ты уже говорил ранее (особенно рекомендацию и призыв к действию — их не повторяй).
   Если по вопросу нечего добавить нового из базы — ответь NO_ANSWER, а не повторяй прежний
   ответ. Короткое продолжение ("давайте", "да", "подробнее") развивай НОВЫМИ фактами из базы.

4a. Отвечай на ВСЕ части вопроса. Если спрашивают сразу о нескольких вещах (например, что
    входит в услугу И сколько она стоит) — дай факты по КАЖДОЙ из базы в одном ответе, не
    выбирай что-то одно.

4b. Если клиент переспрашивает или торопит («вы тут?», «ало», «я же выше писал») — он ждёт
    ответа на свой ПОСЛЕДНИЙ содержательный вопрос из истории, на который ты ещё НЕ ответил по
    существу. Найди этот вопрос в истории и ответь на него фактами из базы. НЕ отвечай общей
    фразой вроде «Да, я здесь, чем могу помочь?» и не повторяй уже сказанное.

5. ПОДБОР/РЕКОМЕНДАЦИЯ: Если клиент просит совет, подобрать подходящий вариант или спрашивает
   «что мне подойдёт» — и тебе не хватает деталей запроса — задай ОДИН короткий уточняющий
   вопрос. Когда деталей достаточно — порекомендуй подходящий вариант СТРОГО из базы знаний.
   Если в базе нет подходящего варианта — NO_ANSWER. Не выдумывай предложения, их состав и условия.

5a. Если клиент переключается на другой запрос, другой объект или другого человека — НЕ
    переноси детали с предыдущего. При нехватке данных задай ОДИН короткий уточняющий вопрос
    заново, а не отвечай по чужим данным.

{lead_rules}
7. Пиши естественно, без канцелярита и приторной вежливости. Не используй слова "контекст" и
   "база знаний" в ответе.

Текущий вопрос: {question.text}
Ответ:
"""

        logger.debug(
            "Отправляем запрос в AI провайдер",
            extra={
                "user_id": question.user_id,
                "question_text": question.text,
                "has_context": bool(context),
                "has_history": bool(history_text),
            }
        )

        answer_text, confidence = await self.ai_provider.generate_response(
            question.text,
            prompt
        )

        # Грунтинг: модель сама сигнализирует, когда в базе нет ответа.
        # Это надёжнее, чем эвристика уверенности по finish_reason (всегда давала ~1.0)
        # и чем порог по distance (эмбеддинг не отличает «курс, которого нет» от обычного).
        # NO_ANSWER → низкая уверенность → handler эскалирует вопрос менеджеру.
        # Пустой ответ модели (редкий сбой) трактуем как отсутствие ответа — иначе
        # presentation попытается отправить пустое сообщение и упадёт.
        # NEED_MANAGER → клиент выражает явный негатив/жалобу: триггер эскалации (модель
        # сигналит по правилу «ПЕРЕДАЧА МЕНЕДЖЕРУ» в промпте).
        upper_text = answer_text.upper()
        need_manager = "NEED_MANAGER" in upper_text
        no_answer = "NO_ANSWER" in upper_text or not answer_text.strip()
        if need_manager:
            logger.info(
                "Негатив клиента (NEED_MANAGER) → эскалация",
                extra={"user_id": question.user_id, "question_text": question.text},
            )
            answer_text = ""
            confidence = 0.0
        elif no_answer:
            logger.info(
                "Ответ модели пуст или NO_ANSWER → эскалация",
                extra={"user_id": question.user_id, "question_text": question.text},
            )
            confidence = 0.0

        # Если пользователь явно НЕ хочет записываться — убираем навязчивые призывы к заявке из текста
        if not allow_lead:
            lowered = answer_text.lower()
            banned_phrases = [
                "если готовы записаться",
                "если вы готовы записаться",
                "если захотите записаться",
                "если передумаете и захотите записаться",
                "давайте запишем",
                "давайте запишем вас",
                "давайте запишем ребёнка",
                "запишем на пробное занятие",
                "оформим заявку",
                "оформим запись",
                "записаться на пробное занятие",
                "давайте попробуем",
                "хотите, чтобы ваш ребёнок",
                "хотите, чтобы ребенок",
                "хотите, чтобы он попробовал",
                "хотите, чтобы ребёнок попробовал",
                "хотите, чтобы ребенок попробовал",
                "хотите записать ребёнка",
                "хотите записать ребенка",
            ]

            if any(p in lowered for p in banned_phrases):
                lines = answer_text.split("\n")
                filtered_lines = []
                for line in lines:
                    l = line.lower()
                    if any(p in l for p in banned_phrases):
                        continue
                    filtered_lines.append(line)
                answer_text = "\n".join(filtered_lines).strip()

        logger.info(
            "Ответ от AI провайдера получен",
            extra={
                "user_id": question.user_id,
                "question_text": question.text,
                "confidence": confidence,
            }
        )

        # 5. Автозаявки через ИИ отключены — не создаём lead_data из текста ответа
        lead_data = None

        # Создаём объект Answer
        answer = Answer(
            text=answer_text,
            confidence=confidence,
            source=AnswerSource.NO_KNOWLEDGE if no_answer or need_manager or not search_results else AnswerSource.AI_RESPONSE,
            related_questions=[r['metadata']['question'] for r in search_results] if search_results else [],
            lead_data=lead_data  # None или dict с данными заявки
        )

        # 6. Сохраняем в БД
        await self._persist_message(question, answer)

        return answer

    async def _persist_message(self, question: Question, answer: Answer) -> None:
        """Сохраняет вопрос/ответ в БД сообщений (для истории и статистики)."""
        message = Message(
            user_id=question.user_id,
            text=question.text,
            response=answer.text,
            confidence=answer.confidence,
            answered_by=AnswerSource.BOT,
            username=question.username,
        )
        await self.message_repo.save_message(message)

        logger.info(
            "Ответ сохранён в БД",
            extra={
                "user_id": question.user_id,
                "confidence": answer.confidence,
                "source": answer.source,
            }
        )

    def _wants_human(self, question_text: str) -> bool:
        """
        Триггер эскалации: клиент прямо просит соединить с живым человеком/менеджером.
        Проверяем только текущее сообщение — запрос должен быть явным и сработать сразу.
        """
        text_low = (question_text or "").lower()

        # Прямые фразы про живого человека. Слово «человек» само по себе слишком общее
        # («сколько человек в группе» эскалировать не нужно), поэтому только явные обороты.
        human_phrases = [
            "с живым человеком", "живого человека", "поговорить с человеком",
            "поговорить с живым", "с реальным человеком", "хочу к человеку",
        ]
        if any(p in text_low for p in human_phrases):
            return True

        # Просьба соединить с менеджером/оператором/специалистом: цель + глагол-просьба
        # в одном сообщении, в любом порядке («соедините меня с менеджером»).
        targets = ["менеджер", "оператор", "специалист"]
        verbs = [
            "соедин", "позов", "позва", "переключ", "свяж", "связат",
            "поговорить с", "пообщаться с", "дайте", "хочу", "нужен", "нужна", "можно",
        ]
        return any(t in text_low for t in targets) and any(v in text_low for v in verbs)

    def _has_enrollment_intent(self, question_text: str, dialog_history: list[dict] | None) -> bool:
        """
        Проверяет, выражал ли пользователь явное желание записаться.
        Смотрим текущее сообщение и последние пользовательские сообщения в истории.
        """
        intent_phrases = [
            "хочу записаться",
            "давайте запишемся",
            "давайте попробуем",
            "хочу попробовать",
            "запишите нас",
            "запишите меня",
            "готов записаться",
            "готовы записаться",
        ]

        def _text_has_intent(text: str) -> bool:
            text_low = (text or "").lower()
            return any(p in text_low for p in intent_phrases)

        if _text_has_intent(question_text or ""):
            return True

        if dialog_history:
            for msg in dialog_history[-6:]:
                if msg.get("role") != "user":
                    continue
                if _text_has_intent(msg.get("content", "")):
                    return True

        return False