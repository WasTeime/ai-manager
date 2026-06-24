from domain.interfaces.repositories import IEscalationRepository
from domain.entities.enums import EscalationStatus
from typing import List, Dict, Optional
import logging


logger = logging.getLogger(__name__)


class EscalationService:
    """Сервис эскалации вопросов менеджеру"""

    def __init__(self, escalation_repo: IEscalationRepository):
        self.escalation_repo = escalation_repo

    async def escalate(
            self,
            user_id: int,
            username: str,
            question: str,
            channel: str = "telegram",
    ) -> int:
        """
        Создаёт эскалацию в БД

        Args:
            channel: канал, из которого пришёл вопрос (telegram/vk) — нужен,
                     чтобы доставить ответ менеджера обратно в тот же канал.

        Returns:
            ID созданной эскалации
        """
        escalation_id = await self.escalation_repo.save_escalation(
            user_id=user_id,
            username=username,
            question=question,
            channel=channel,
        )

        logger.info(
            "Создана эскалация вопроса",
            extra={
                "escalation_id": escalation_id,
                "user_id": user_id,
                "username": username,
                "question": question,
                "channel": channel,
            }
        )

        return escalation_id

    async def get_pending_escalations(self) -> List[Dict]:
        """Получить все нерешённые эскалации"""
        pending = await self.escalation_repo.get_pending_escalations()

        logger.debug(
            "Запрошен список нерешённых эскалаций",
            extra={
                "count": len(pending),
            }
        )

        return pending

    async def get_escalation_by_id(self, escalation_id: int) -> Optional[Dict]:
        """Получить эскалацию по ID"""
        escalation = await self.escalation_repo.get_escalation_by_id(escalation_id)

        logger.debug(
            "Запрошена эскалация по ID",
            extra={
                "escalation_id": escalation_id,
                "found": escalation is not None,
            }
        )

        return escalation

    async def resolve_escalation(
            self,
            escalation_id: int,
            manager_id: int,
            manager_answer: str,
            manager_name: str | None = None,
    ):
        """
        Отмечает эскалацию как решённую

        Args:
            escalation_id: ID эскалации
            manager_id: ID менеджера который ответил
            manager_answer: Ответ менеджера
            manager_name: Отображаемое имя менеджера (для статистики)
        """
        await self.escalation_repo.resolve_escalation(
            escalation_id=escalation_id,
            manager_id=manager_id,
            manager_answer=manager_answer,
            manager_name=manager_name,
            status=EscalationStatus.ANSWERED,
        )

        logger.info(
            "Эскалация помечена как решённая",
            extra={
                "escalation_id": escalation_id,
                "manager_id": manager_id,
            }
        )

    async def delete_escalation(self, escalation_id: int) -> None:
        """Удаляет эскалацию (из админ-панели)."""
        await self.escalation_repo.delete_escalation(escalation_id)
        logger.info("Эскалация удалена", extra={"escalation_id": escalation_id})
