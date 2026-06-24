from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from domain.entities.enums import AnswerSource


@dataclass
class Message:
    user_id: int
    text: str
    response: Optional[str] = None
    confidence: float = 0.0
    answered_by: AnswerSource = AnswerSource.BOT
    username: Optional[str] = None  # отображаемое имя автора (для статистики)
    id: Optional[int] = None
    created_at: Optional[datetime] = None

    def is_confident(self, threshold: float = 0.7) -> bool:
        """Бизнес-логика: уверен ли бот в ответе"""
        return self.confidence >= threshold

    def needs_escalation(self) -> bool:
        """Нужна ли эскалация менеджеру"""
        return not self.is_confident()