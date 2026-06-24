from domain.interfaces.repositories import IKnowledgeRepository
from domain.entities.enums import QuestionCategory, KnowledgeSource
import logging

logger = logging.getLogger(__name__)


class LearningService:
    """
    Сервис обучения бота на ответах менеджера
    ЭТО КЛЮЧЕВОЙ СЕРВИС - тут происходит магия самообучения!
    """

    def __init__(self, knowledge_repo: IKnowledgeRepository):
        self.knowledge_repo = knowledge_repo

    async def learn_from_manager(
            self,
            question: str,
            answer: str,
            category: QuestionCategory = QuestionCategory.MANAGER_ESCALATION,
    ):
        """
        Добавляет ответ менеджера в базу знаний

        После этого бот будет отвечать на похожие вопросы сам!

        Args:
            question: Вопрос пользователя
            answer: Ответ менеджера
            category: Категория (manager_escalation)
        """
        try:
            await self.knowledge_repo.add_qa_pair(
                question=question,
                answer=answer,
                category=category,
                source=KnowledgeSource.MANAGER,
            )

            logger.info(f"✅ Бот обучен: \nВопрос: {question}\n Ответ: {answer}\n")

        except Exception as e:
            logger.error(f"❌ Ошибка обучения бота: {e}\n\n")
            raise
