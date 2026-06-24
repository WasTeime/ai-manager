from enum import Enum


class EscalationStatus(str, Enum):
    PENDING = "pending"
    ANSWERED = "answered"


class AnswerSource(str, Enum):
    BOT = "bot"
    MANAGER = "manager"
    AI_RESPONSE = "ai_response"
    NO_KNOWLEDGE = "no_knowledge"


class QuestionCategory(str, Enum):
    GENERAL = "general"
    MANAGER_ESCALATION = "manager_escalation"


class KnowledgeSource(str, Enum):
    MANUAL = "manual"
    MANAGER = "manager"
    INITIAL = "initial"
    DOCUMENT = "document"
    GENERATED = "generated"  # авто-сгенерированные формулировки вопросов (для лучшего поиска)
