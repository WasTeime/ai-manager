from dataclasses import dataclass, field
from typing import List, Optional
from domain.entities.enums import AnswerSource


@dataclass
class Answer:
    text: str
    confidence: float
    source: AnswerSource
    related_questions: List[str] = field(default_factory=list)
    lead_data: Optional[dict] = None  # Данные заявки, если пользователь хочет записаться