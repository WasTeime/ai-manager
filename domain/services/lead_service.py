"""Доменный сервис заявок на пробное занятие.

Сохраняет оформленные заявки (для статистики конверсии «диалог → заявка»).
Уведомление менеджеров остаётся в presentation — это разные ответственности.
"""

import logging

from domain.interfaces.repositories import ILeadRepository

logger = logging.getLogger(__name__)


class LeadService:
    """Регистрация заявок на пробное занятие."""

    def __init__(self, lead_repo: ILeadRepository):
        self.lead_repo = lead_repo

    async def register_lead(self, user_id: int, username: str | None, lead_data: dict) -> int:
        """Сохраняет заявку и возвращает её ID."""
        lead_id = await self.lead_repo.save_lead(user_id, username, lead_data)
        logger.info("Заявка сохранена", extra={"lead_id": lead_id, "user_id": user_id})
        return lead_id
