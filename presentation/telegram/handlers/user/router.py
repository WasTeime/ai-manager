from aiogram import Router
from domain.services.question_service import QuestionService
from domain.services.escalation_service import EscalationService
from domain.services.dialog_service import DialogService
from domain.services.lead_service import LeadService

router = Router(name='user')

question_service: QuestionService = None
escalation_service: EscalationService = None
dialog_service: DialogService = None
lead_service: LeadService = None


def setup_services(
    q_service: QuestionService,
    e_service: EscalationService,
    d_service: DialogService,
    l_service: LeadService,
):
    global question_service, escalation_service, dialog_service, lead_service
    question_service = q_service
    escalation_service = e_service
    dialog_service = d_service
    lead_service = l_service


def get_question_service() -> QuestionService:
    return question_service


def get_escalation_service() -> EscalationService:
    return escalation_service


def get_dialog_service() -> DialogService:
    return dialog_service


def get_lead_service() -> LeadService:
    return lead_service
