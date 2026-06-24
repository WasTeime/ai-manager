from dataclasses import dataclass
from typing import Optional

@dataclass
class Question:
    """Сущность вопроса"""
    text: str
    user_id: int
    username: Optional[str] = None  # отображаемое имя автора (@username или имя из Telegram)
    #TODO как определять категории (можно тоже скармливать нейронке, но нужны ли вообще эти категории?)
    category: Optional[str] = None