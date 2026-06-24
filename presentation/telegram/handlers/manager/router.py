from aiogram import Router
from domain.services.learning_service import LearningService
from domain.services.escalation_service import EscalationService
from domain.interfaces.repositories import IStatisticsRepository

router = Router(name='manager')

learning_service: LearningService = None
escalation_service: EscalationService = None
statistics_repo: IStatisticsRepository = None


def setup_services(
        l_service: LearningService,
        e_service: EscalationService,
        s_repo: IStatisticsRepository,
):
    global learning_service, escalation_service, statistics_repo
    learning_service = l_service
    escalation_service = e_service
    statistics_repo = s_repo


def get_learning_service() -> LearningService:
    return learning_service


def get_escalation_service() -> EscalationService:
    return escalation_service


def get_statistics_repo() -> IStatisticsRepository:
    return statistics_repo
