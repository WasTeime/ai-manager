from abc import ABC, abstractmethod
from typing import List, Dict, Optional
from domain.entities.message import Message
from domain.entities.enums import EscalationStatus, QuestionCategory, KnowledgeSource


class IKnowledgeRepository(ABC):
    """Интерфейс для работы с базой знаний"""

    @abstractmethod
    async def search_similar_qa(self, question: str, limit: int = 3) -> List[Dict]:
        """Поиск похожих вопросов"""
        pass

    @abstractmethod
    async def add_qa_pair(
        self,
        question: str,
        answer: str,
        category: QuestionCategory = QuestionCategory.GENERAL,
        source: KnowledgeSource = KnowledgeSource.MANUAL,
    ):
        """Добавление пары вопрос-ответ"""
        pass

    @abstractmethod
    async def get_count(self, source: str | None = None) -> int:
        """Количество записей; если задан source — только этого источника"""
        pass

    @abstractmethod
    async def get_all_qa(self, offset: int = 0, limit: int = 50, source: str | None = None) -> List[Dict]:
        """Список записей базы знаний с пагинацией; source — фильтр по источнику (админ-панель)"""
        pass

    @abstractmethod
    async def delete_qa(self, doc_id: str) -> None:
        """Удалить запись базы знаний по ID (для админ-панели)"""
        pass

    @abstractmethod
    async def update_qa(self, doc_id: str, question: str, answer: str) -> bool:
        """Обновить запись базы знаний. Возвращает False, если записи нет (админ-панель)"""
        pass

    @abstractmethod
    async def search_text(self, query: str, limit: int = 50) -> List[Dict]:
        """Текстовый (подстрочный) поиск по вопросу/ответу с возвратом ID (админ-панель)"""
        pass

    @abstractmethod
    async def search_qa(self, query: str, limit: int = 20) -> List[Dict]:
        """Семантический поиск по базе знаний с возвратом ID записей (админ-панель)"""
        pass


class IBusinessProfileRepository(ABC):
    """Интерфейс хранилища профиля компании (контекст бизнеса для системного промпта)."""

    @abstractmethod
    async def get_profile(self) -> Dict:
        """Текущий профиль компании (пустой dict, если ещё не заполнен)."""
        pass

    @abstractmethod
    async def save_profile(self, profile: Dict) -> None:
        """Сохранить (полностью заменить) профиль компании."""
        pass


class IMessageRepository(ABC):
    """Интерфейс для работы с сообщениями"""

    @abstractmethod
    async def save_message(self, message: Message) -> int:
        """Сохранить сообщение"""
        pass

    @abstractmethod
    async def get_history_messages_by_user(self, user_id: int) -> List[Message]:
        """Получить историю пользователя"""
        pass


class IEscalationRepository(ABC):
    """Интерфейс для работы с эскалациями"""

    @abstractmethod
    async def save_escalation(
        self, user_id: int, username: str, question: str, channel: str = "telegram"
    ) -> int:
        """Сохранить эскалацию (channel — канал, из которого пришёл вопрос)"""
        pass

    @abstractmethod
    async def get_pending_escalations(self) -> List[Dict]:
        """Получить нерешённые эскалации"""
        pass

    @abstractmethod
    async def get_escalation_by_id(self, escalation_id: int) -> Optional[Dict]:
        """Получить эскалацию по ID"""
        pass

    @abstractmethod
    async def resolve_escalation(
        self,
        escalation_id: int,
        manager_id: int,
        manager_answer: str,
        manager_name: str | None = None,
        status: EscalationStatus = EscalationStatus.ANSWERED,
    ):
        """Решить эскалацию"""
        pass

    @abstractmethod
    async def delete_escalation(self, escalation_id: int) -> None:
        """Удалить эскалацию (например, нерелевантный вопрос из админ-панели)"""
        pass


class ILeadRepository(ABC):
    """Интерфейс хранилища заявок на пробное занятие."""

    @abstractmethod
    async def save_lead(self, user_id: int, username: str | None, lead_data: Dict) -> int:
        """Сохранить оформленную заявку. Возвращает её ID."""
        pass


class IStatisticsRepository(ABC):
    """Интерфейс для получения статистики"""

    @abstractmethod
    async def get_statistics(self) -> Dict:
        """Получить статистику"""
        pass


class IAIProvider(ABC):
    """Интерфейс для AI провайдера"""

    @abstractmethod
    async def generate_response(self, question: str, context: str) -> tuple[str, float]:
        """Генерация ответа. Возвращает (ответ, уверенность)"""
        pass

    @abstractmethod
    async def chat(
        self,
        messages: List[Dict],
        max_tokens: int = 800,
        temperature: float = 0.4,
    ) -> str:
        """Многоходовой чат: messages = [{role, content}, ...] → текст ответа модели."""
        pass
