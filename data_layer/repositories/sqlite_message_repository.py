import json
import aiosqlite
from typing import List, Dict, Optional
from domain.entities.message import Message
from domain.entities.enums import AnswerSource, EscalationStatus
from domain.interfaces.repositories import (
    IMessageRepository,
    IEscalationRepository,
    IStatisticsRepository,
    ILeadRepository,
)
from datetime import datetime
from config import settings


class SQLiteMessageRepository(IMessageRepository):
    """Репозиторий сообщений через SQLite"""

    def __init__(self, db_path: str):
        self.db_path = db_path

    async def save_message(self, message: Message) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                INSERT INTO messages
                (user_id, username, text, response, confidence, answered_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.user_id,
                    message.username,
                    message.text,
                    message.response,
                    message.confidence,
                    message.answered_by.value,
                    message.created_at or datetime.now()
                )
            )
            await db.commit()
            return cursor.lastrowid

    async def get_history_messages_by_user(self, user_id: int) -> List[Message]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                    "SELECT * FROM messages WHERE user_id = ? ORDER BY created_at DESC LIMIT 50",
                    (user_id,)
            ) as cursor:
                rows = await cursor.fetchall()
                return [
                    Message(
                        id=row['id'],
                        user_id=row['user_id'],
                        username=row['username'],
                        text=row['text'],
                        response=row['response'],
                        confidence=row['confidence'],
                        answered_by=AnswerSource(row['answered_by']),
                        created_at=row['created_at']
                    )
                    for row in rows
                ]


class SQLiteEscalationRepository(IEscalationRepository):
    """Репозиторий эскалаций через SQLite"""

    def __init__(self, db_path: str):
        self.db_path = db_path

    async def save_escalation(
        self, user_id: int, username: str, question: str, channel: str = "telegram"
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                INSERT INTO escalations
                (user_id, username, question, status, channel, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, username, question, EscalationStatus.PENDING.value, channel, datetime.now())
            )
            await db.commit()
            return cursor.lastrowid

    async def get_pending_escalations(self) -> List[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                    """
                    SELECT * FROM escalations
                    WHERE status = ?
                    ORDER BY created_at ASC
                    """,
                    (EscalationStatus.PENDING.value,)
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def get_escalation_by_id(self, escalation_id: int) -> Optional[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                    "SELECT * FROM escalations WHERE id = ?",
                    (escalation_id,)
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def resolve_escalation(
            self,
            escalation_id: int,
            manager_id: int,
            manager_answer: str,
            manager_name: str | None = None,
            status: EscalationStatus = EscalationStatus.ANSWERED,
    ):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                UPDATE escalations
                SET manager_id = ?,
                    manager_name = ?,
                    manager_answer = ?,
                    status = ?,
                    resolved_at = ?
                WHERE id = ?
                """,
                (manager_id, manager_name, manager_answer, status.value, datetime.now(), escalation_id)
            )
            await db.commit()

    async def delete_escalation(self, escalation_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM escalations WHERE id = ?", (escalation_id,))
            await db.commit()


class SQLiteLeadRepository(ILeadRepository):
    """Репозиторий заявок на пробное занятие через SQLite."""

    def __init__(self, db_path: str):
        self.db_path = db_path

    async def save_lead(self, user_id: int, username: str | None, lead_data: Dict) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "INSERT INTO leads (user_id, username, data, created_at) VALUES (?, ?, ?, ?)",
                (user_id, username, json.dumps(lead_data, ensure_ascii=False), datetime.now()),
            )
            await db.commit()
            return cursor.lastrowid


# Разбивает сообщения каждого пользователя на сессии (диалоги): пауза больше
# :gap_min минут начинает новую сессию. Учитываем сессии из ≥2 сообщений —
# одиночное сообщение не считаем «общением». :gap_min подставляется параметром.
_SESSIONS_CTE = """
WITH ordered AS (
    SELECT user_id,
           username,
           created_at,
           julianday(created_at) AS jd,
           LAG(julianday(created_at)) OVER (PARTITION BY user_id ORDER BY created_at) AS prev_jd
    FROM messages
),
marked AS (
    SELECT user_id, username, created_at, jd,
           CASE WHEN prev_jd IS NULL OR (jd - prev_jd) * 1440.0 > ? THEN 1 ELSE 0 END AS is_new
    FROM ordered
),
numbered AS (
    SELECT user_id, username, created_at, jd,
           SUM(is_new) OVER (PARTITION BY user_id ORDER BY created_at ROWS UNBOUNDED PRECEDING) AS session_no
    FROM marked
),
sessions AS (
    SELECT user_id,
           MAX(username) AS username,
           COUNT(*) AS msg_count,
           (MAX(jd) - MIN(jd)) * 86400.0 AS duration_sec,
           MIN(created_at) AS started_at
    FROM numbered
    GROUP BY user_id, session_no
    HAVING COUNT(*) >= 2
)
"""


class SQLiteStatisticsRepository(IStatisticsRepository):
    """Репозиторий статистики через SQLite"""

    def __init__(self, db_path: str):
        self.db_path = db_path

    async def get_statistics(self) -> Dict:
        threshold = settings.confidence_threshold
        gap_min = settings.session_gap_minutes
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT COUNT(*) FROM messages")
            total_messages = (await cursor.fetchone())[0]

            # «Ответы бота» = вопросы, на которые бот ответил сам (не ушли в эскалацию).
            # Эскалированные сообщения сохраняются с confidence ниже порога (NO_ANSWER → 0.0),
            # поэтому уверенные ответы = confidence >= порога.
            cursor = await db.execute(
                "SELECT COUNT(*) FROM messages WHERE confidence >= ?",
                (threshold,)
            )
            bot_answers = (await cursor.fetchone())[0]

            # Ответы менеджера живут в таблице escalations (не в messages).
            cursor = await db.execute(
                "SELECT COUNT(*) FROM escalations WHERE status = ?",
                (EscalationStatus.ANSWERED.value,)
            )
            manager_answers = (await cursor.fetchone())[0]

            cursor = await db.execute(
                "SELECT COUNT(*) FROM escalations WHERE status = ?",
                (EscalationStatus.PENDING.value,)
            )
            pending_escalations = (await cursor.fetchone())[0]

            cursor = await db.execute("SELECT COUNT(DISTINCT user_id) FROM messages")
            unique_users = (await cursor.fetchone())[0]

            # Заявки на пробное (для конверсии «диалог → заявка»).
            cursor = await db.execute("SELECT COUNT(*) FROM leads")
            trials_count = (await cursor.fetchone())[0]

            # Средняя скорость ответа менеджера (в секундах) по закрытым эскалациям.
            cursor = await db.execute(
                """
                SELECT AVG((julianday(resolved_at) - julianday(created_at)) * 86400.0)
                FROM escalations
                WHERE status = ? AND resolved_at IS NOT NULL
                """,
                (EscalationStatus.ANSWERED.value,)
            )
            avg_manager_response_seconds = (await cursor.fetchone())[0] or 0.0

            # Среднее время общения (сек) по сессиям-диалогам (пауза > порога = новая сессия).
            cursor = await db.execute(
                f"{_SESSIONS_CTE} SELECT AVG(duration_sec), COUNT(*) FROM sessions",
                (gap_min,)
            )
            avg_row = await cursor.fetchone()
            avg_session_seconds = avg_row[0] or 0.0
            session_count = avg_row[1] or 0

            # Топ-3 самых коротких и самых длинных сессий (с числом сообщений).
            db.row_factory = aiosqlite.Row
            async with db.execute(
                f"{_SESSIONS_CTE} SELECT user_id, username, msg_count, duration_sec, started_at "
                "FROM sessions ORDER BY duration_sec ASC, msg_count ASC LIMIT 3",
                (gap_min,)
            ) as sc:
                shortest_sessions = [self._session_row(r) for r in await sc.fetchall()]
            async with db.execute(
                f"{_SESSIONS_CTE} SELECT user_id, username, msg_count, duration_sec, started_at "
                "FROM sessions ORDER BY duration_sec DESC, msg_count DESC LIMIT 3",
                (gap_min,)
            ) as sc:
                longest_sessions = [self._session_row(r) for r in await sc.fetchall()]

            # Сводка по каждому менеджеру: число закрытых эскалаций и средняя скорость.
            async with db.execute(
                """
                SELECT manager_id,
                       MAX(manager_name) AS manager_name,
                       COUNT(*) AS answered,
                       AVG((julianday(resolved_at) - julianday(created_at)) * 86400.0) AS avg_sec
                FROM escalations
                WHERE status = ? AND manager_id IS NOT NULL AND resolved_at IS NOT NULL
                GROUP BY manager_id
                ORDER BY answered DESC
                """,
                (EscalationStatus.ANSWERED.value,)
            ) as mc:
                managers = [
                    {
                        'manager_id': row['manager_id'],
                        'manager_name': row['manager_name'],
                        'answered': row['answered'],
                        'avg_response_seconds': row['avg_sec'] or 0.0,
                    }
                    for row in await mc.fetchall()
                ]

            return {
                'total_messages': total_messages,
                'bot_answers': bot_answers,
                'manager_answers': manager_answers,
                'pending_escalations': pending_escalations,
                'unique_users': unique_users,
                'avg_manager_response_seconds': avg_manager_response_seconds,
                'avg_session_seconds': avg_session_seconds,
                'session_count': session_count,
                'trials_count': trials_count,
                'trial_conversion': (trials_count / session_count * 100) if session_count > 0 else 0,
                'shortest_sessions': shortest_sessions,
                'longest_sessions': longest_sessions,
                'managers': managers,
                'bot_percentage': (bot_answers / total_messages * 100) if total_messages > 0 else 0,
                'manager_percentage': (manager_answers / total_messages * 100) if total_messages > 0 else 0
            }

    @staticmethod
    def _session_row(row: aiosqlite.Row) -> Dict:
        """Строка сессии БД → словарь для статистики (длительность, число сообщений)."""
        return {
            'user_id': row['user_id'],
            'username': row['username'],
            'messages': row['msg_count'],
            'duration_seconds': row['duration_sec'] or 0.0,
            'started_at': row['started_at'],
        }
