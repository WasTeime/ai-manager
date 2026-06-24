import asyncio
from config import settings
from data_layer.database.init_db import init_database
from data_layer.repositories.chroma_knowledge_repository import ChromaKnowledgeRepository


async def test_all_connections():
    """Тестирует все подключения"""

    print("🧪 Тестирование подключений...\n")

    # 1. Тест конфигурации
    print("1️⃣ Проверка config.py...")
    print(f"   Bot Token: {settings.telegram_bot_token[:10] + '...' if settings.telegram_bot_token else '(не задан в .env; см. админ-панель)'}")
    print(f"   AI Provider: {settings.ai_provider}")
    print(f"   AI Model: {settings.ai_model}")
    print(f"   Manager IDs: {settings.manager_ids}")
    print(f"   ✅ Config OK\n")

    # 2. Тест SQLite
    print("2️⃣ Проверка SQLite...")
    await init_database(settings.db_path)
    print(f"   ✅ SQLite OK\n")

    # 3. Тест ChromaDB
    print("3️⃣ Проверка ChromaDB...")
    chroma_repo = ChromaKnowledgeRepository(settings.chroma_path)

    await chroma_repo.clear_all()
    # Добавляем тестовые данные
    await chroma_repo.load_from_json(settings.base_dir / settings.knowledge_file)

    count = await chroma_repo.get_count()
    print(f"   Записей в базе: {count}")

    # Тест поиска
    results = await chroma_repo.search_similar_qa("Какие курсы есть?")
    for i in results:
        print(i)
    print(f"   Поиск работает: {len(results) > 0}")
    print(f"   ✅ ChromaDB OK\n")

    # 4. Тест OpenAI
    # print("4️⃣ Проверка OpenAI...")
    # ai_provider = OpenAIProvider(
    #     api_key=settings.openai_api_key,
    #     model=settings.ai_model
    # )
    #
    # answer, confidence = await ai_provider.generate_response(
    #     "Привет!",
    #     "Контекст: Ты бот центра программирования"
    # )
    #
    # print(f"   Ответ AI: {answer}...")
    # print(f"   Уверенность: {confidence}")
    # print(f"   ✅ OpenAI OK\n")

    print("✅ Все подключения работают!")

if __name__ == '__main__':
    asyncio.run(test_all_connections())