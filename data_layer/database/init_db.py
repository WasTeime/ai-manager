# data/database/init_db.py

import aiosqlite
from pathlib import Path

CREATE_MESSAGES_TABLE = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    username TEXT,
    text TEXT NOT NULL,
    response TEXT,
    confidence REAL DEFAULT 0.0,
    answered_by TEXT DEFAULT 'bot',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
"""

CREATE_ESCALATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS escalations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    username TEXT,
    question TEXT NOT NULL,
    manager_id INTEGER,
    manager_name TEXT,
    manager_answer TEXT,
    status TEXT DEFAULT 'pending',
    channel TEXT DEFAULT 'telegram',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP
)
"""

CREATE_LEADS_TABLE = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    username TEXT,
    data TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
"""

CREATE_USERS_TABLE = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    last_name TEXT,
    patronymic TEXT,
    is_manager BOOLEAN DEFAULT 0,
    last_interaction TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
"""

CREATE_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_messages_user_id ON messages(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_messages_created_at ON messages(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_escalations_status ON escalations(status)",
    "CREATE INDEX IF NOT EXISTS idx_escalations_user_id ON escalations(user_id)"
]


async def is_database_empty(db_path: str) -> bool:
    """
    Проверяет нужна ли инициализация БД.
    Возвращает True если файл не существует или таблицы ещё не созданы.
    """
    if not Path(db_path).exists():
        return True

    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('messages', 'escalations', 'users')"
        )
        count = await cursor.fetchone()
        return count[0] < 3  # если не все 3 таблицы созданы — инициализируем


async def migrate_database(db_path: str):
    """Идемпотентные миграции схемы для уже существующих БД.

    Запускается на каждом старте: добавляет недостающие колонки, не трогая данные.
    """
    if not Path(db_path).exists():
        return

    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute("PRAGMA table_info(escalations)")
        columns = {row[1] for row in await cursor.fetchall()}
        if "manager_name" not in columns:
            await db.execute("ALTER TABLE escalations ADD COLUMN manager_name TEXT")
            await db.commit()
        if "channel" not in columns:
            await db.execute("ALTER TABLE escalations ADD COLUMN channel TEXT DEFAULT 'telegram'")
            await db.commit()

        # Таблица заявок на пробное добавлена позже — создаём для уже существующих БД.
        await db.execute(CREATE_LEADS_TABLE)
        await db.commit()


async def init_database(db_path: str):
    """Инициализирует SQLite базу данных"""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    async with aiosqlite.connect(db_path) as db:
        await db.execute(CREATE_MESSAGES_TABLE)
        await db.execute(CREATE_ESCALATIONS_TABLE)
        await db.execute(CREATE_LEADS_TABLE)
        await db.execute(CREATE_USERS_TABLE)

        for index_sql in CREATE_INDEXES:
            await db.execute(index_sql)

        await db.commit()

    print(f"✅ База данных инициализирована: {db_path}")


async def reset_database(db_path: str):
    """Полностью очищает базу данных (только для разработки)"""
    async with aiosqlite.connect(db_path) as db:
        await db.execute("DROP TABLE IF EXISTS messages")
        await db.execute("DROP TABLE IF EXISTS escalations")
        await db.execute("DROP TABLE IF EXISTS leads")
        await db.execute("DROP TABLE IF EXISTS users")
        await db.commit()

    await init_database(db_path)
    print(f"🔄 База данных сброшена: {db_path}")


if __name__ == '__main__':
    import asyncio
    from config import settings

    asyncio.run(init_database(settings.db_path))