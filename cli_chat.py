import asyncio
import sys
from config import settings
from data_layer.repositories.chroma_knowledge_repository import ChromaKnowledgeRepository
from data_layer.repositories.ai_provider import AIProvider


async def main():
    print("🚀 Запуск CLI базы знаний Soft Skills School")
    print("Введите 'выход' или 'exit' для завершения.\n")

    # Инициализируем репозитории
    chroma_repo = ChromaKnowledgeRepository(settings.chroma_path)

    ai_provider = AIProvider(
        api_key=settings.ai_api_key,
        model=settings.ai_model
    )

    while True:
        question = input("\n❓ Ваш вопрос: ").strip()

        if question.lower() in ['выход', 'exit', 'quit']:
            break

        if not question:
            continue

        # 1. Ищем информацию в ChromaDB
        search_results = await chroma_repo.search_similar_qa(question, limit=3)

        if not search_results:
            print("🤖 Хм, я ничего не нашел в базе знаний.")
            continue

        # 2. Формируем контекст из найденных документов
        # Мы берем и вопрос, и ответ из метаданных, чтобы у модели было больше данных
        context_parts = []
        for res in search_results:
            q = res['metadata']['question']
            a = res['document']
            context_parts.append(f"Вопрос: {q}\nОтвет: {a}")

        context = "\n\n".join(context_parts)

        # 3. Логика ответа (пока без OpenAI — просто выводим что нашли)
        print("\n🔍 Найденная информация в базе:")
        print("-" * 30)
        for i, res in enumerate(search_results, 1):
            # Чем меньше distance, тем точнее совпадение
            print(f"{i}. [Дистанция: {res['distance']:.4f}] {res['document']}")
        print("-" * 30)

        # ПЛАН НА БУДУЩЕЕ:
        prompt = f"""
            Ты — доброжелательный администратор детской онлайн-школы программирования.
            Твоя задача: помогать родителям, используя факты из базы знаний.
            
            ИНФОРМАЦИЯ ИЗ БАЗЫ:
            {context}
            
            ТВОИ ПРАВИЛА:
            1. Если вопрос пользователя ЧЕТКИЙ, ответь кратко и тепло, опираясь на факты выше.
            2. Если вопрос пользователя НЕЧЕТКИЙ (например, одно слово "сколько", "как", "где"), не пытайся угадать ответ. 
               Посмотри на предоставленные факты и предложи пользователю выбрать из тех тем, что есть в базе.
               
               Пример: на вопрос "Сколько?" посмотри в факты. Если там есть цена и есть количество занятий, спроси:
               "Уточните, пожалуйста, вас интересует стоимость обучения или длительность занятий?"
            
            3. Если в базе знаний вообще нет ничего похожего на вопрос — отвечай: «Извините, у меня нет точной информации...».
            
            ГОВОРИ ЕСТЕСТВЕННО И ТЕПЛО. НЕ ИСПОЛЬЗУЙ СЛОВО "КОНТЕКСТ" В ОТВЕТЕ.
            
            Вопрос: {question}
            Ответ:
            """
        answer, conf = await ai_provider.generate_response(question, prompt)
        print(f"🤖 Итоговый ответ: {answer}")


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 До встречи!")