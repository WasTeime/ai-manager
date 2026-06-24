import random
import chromadb
from typing import List, Dict
import json
from pathlib import Path
import asyncio
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
from config import settings
from domain.interfaces.repositories import IKnowledgeRepository
from domain.entities.enums import QuestionCategory, KnowledgeSource


# Логика работы с легкой моделью ONNX
class ONNXRussianEmbeddings:
    def __init__(self):
        model_dir = Path(settings.base_dir) / settings.model_onnx_path
        model_path = model_dir / "model.onnx"
        tokenizer_path = model_dir / "tokenizer.json"

        if not model_path.exists():
            raise FileNotFoundError(f"Модель не найдена: {model_path}")

        self.session = ort.InferenceSession(str(model_path))
        self.tokenizer = Tokenizer.from_file(str(tokenizer_path))
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        self.tokenizer.enable_truncation(max_length=512)

    def __call__(self, input: List[str]) -> List[List[float]]:
        if isinstance(input, str):
            texts = [input]

        clean_texts = [
            t.encode('utf-8', 'ignore').decode('utf-8', 'ignore').strip()
            for t in input if isinstance(t, str) and t.strip()
        ]

        if not clean_texts:
            return []

        encoded = self.tokenizer.encode_batch(clean_texts)

        input_ids = np.array([e.ids for e in encoded], dtype=np.int64)
        attention_mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)

        # token_type_ids обычно не нужны для e5/bge → убраны

        outputs = self.session.run(None, {
            "input_ids": input_ids,
            "attention_mask": attention_mask
        })

        token_emb = outputs[0]
        mask = np.expand_dims(attention_mask, -1)
        embeddings = np.sum(token_emb * mask, axis=1) / np.maximum(np.sum(mask, axis=1), 1e-9)

        norm = np.linalg.norm(embeddings, axis=1, keepdims=True)
        return (embeddings / norm).tolist()

class ChromaKnowledgeRepository(IKnowledgeRepository):
    __chromaDB_collection_name__ = "FAQ"
    """Репозиторий для работы с ChromaDB (база знаний)"""

    def __init__(self, chroma_path: str):
        """
        Args:
            chroma_path: Путь к директории хранения ChromaDB
        """
        self.chroma_path = chroma_path

        # Создаём клиент ChromaDB
        self.client = chromadb.PersistentClient(path=chroma_path)

        # Настраиваем функцию для создания эмбеддингов
        # Используем бесплатную модель sentence-transformers
        self.embedding_fn = ONNXRussianEmbeddings()

        # Получаем или создаём коллекцию
        self.collection = self.client.get_or_create_collection(
            name=self.__chromaDB_collection_name__,
            embedding_function=self.embedding_fn,
            metadata={"description": "База знаний FAQ школы программирования Soft Skills"}
        )

    async def search_similar_qa(self, question: str, limit: int = 3) -> List[Dict]:
        """
        Поиск похожих вопросов в базе знаний

        Args:
            question: Вопрос пользователя
            limit: Максимальное количество результатов

        Returns:
            Список словарей с похожими вопросами и ответами
        """
        results = self.collection.query(
            query_texts=[question],
            n_results=limit
        )

        if not results['documents'][0]:
            return []

        similar_qa = []
        for doc, meta, distance in zip(
                results['documents'][0],
                results['metadatas'][0],
                results['distances'][0]
        ):
            cleaned_doc = doc.encode('utf-8', 'ignore').decode('utf-8', 'ignore')
            cleaned_question = meta.get('question', '').encode('utf-8', 'ignore').decode('utf-8', 'ignore')

            similar_qa.append({
                'document': cleaned_doc,
                'metadata': {**meta, 'question': cleaned_question},  # обновляем question
                'distance': distance
            })

        return similar_qa

    async def add_qa_pair(
            self,
            question: str,
            answer: str,
            category: QuestionCategory = QuestionCategory.GENERAL,
            source: KnowledgeSource = KnowledgeSource.MANUAL,
    ):
        """
        Добавляет пару вопрос-ответ в базу знаний

        Args:
            question: Вопрос
            answer: Ответ
            category: Категория (для группировки)
            source: Источник (manual, manager)
        """
        from datetime import datetime

        # Генерируем уникальный ID
        doc_id = f"qa_{int(datetime.now().timestamp() * 1000) + random.randint(1, 10000)}"

        clean_answer = answer.encode('utf-8', 'ignore').decode('utf-8', 'ignore')
        clean_question = question.encode('utf-8', 'ignore').decode('utf-8', 'ignore')

        self.collection.add(
            documents=[clean_answer],
            metadatas=[{
                'question': clean_question,
                'category': category.value,
                'source': source.value,
                'added_at': datetime.now().isoformat()
            }],
            ids=[doc_id]
        )

    async def get_count(self, source: str | None = None) -> int:
        """Возвращает количество записей в базе знаний (опц. только заданного источника)."""
        if source:
            return len(self.collection.get(where={'source': source}, include=[])['ids'])
        return self.collection.count()

    async def get_all_qa(self, offset: int = 0, limit: int = 50, source: str | None = None) -> List[Dict]:
        """
        Возвращает записи базы знаний с пагинацией (для админ-панели).

        Args:
            offset: Сколько записей пропустить
            limit: Сколько записей вернуть
            source: Фильтр по источнику (initial/manager/manual/document); None — все

        Returns:
            Список словарей: id, question, answer, source, category, added_at
        """
        results = self.collection.get(
            where={'source': source} if source else None,
            limit=limit,
            offset=offset,
            include=['documents', 'metadatas'],
        )

        items = []
        for doc_id, doc, meta in zip(
                results['ids'],
                results['documents'],
                results['metadatas'],
        ):
            meta = meta or {}
            items.append({
                'id': doc_id,
                'question': meta.get('question', ''),
                'answer': doc or '',
                'source': meta.get('source', ''),
                'category': meta.get('category', ''),
                'added_at': meta.get('added_at', ''),
            })

        return items

    async def delete_qa(self, doc_id: str) -> None:
        """Удаляет запись базы знаний по ID."""
        self.collection.delete(ids=[doc_id])

    async def update_qa(self, doc_id: str, question: str, answer: str) -> bool:
        """
        Обновляет вопрос и ответ существующей записи.

        Эмбеддинг считается по ответу (документу), поэтому при смене ответа Chroma
        переиндексирует запись. Источник/категория/дата добавления сохраняются.

        Returns:
            False, если записи с таким ID нет.
        """
        from datetime import datetime

        existing = self.collection.get(ids=[doc_id], include=['metadatas'])
        if not existing['ids']:
            return False

        meta = existing['metadatas'][0] or {}
        clean_question = question.encode('utf-8', 'ignore').decode('utf-8', 'ignore')
        clean_answer = answer.encode('utf-8', 'ignore').decode('utf-8', 'ignore')
        meta['question'] = clean_question
        meta['edited_at'] = datetime.now().isoformat()

        self.collection.update(
            ids=[doc_id],
            documents=[clean_answer],
            metadatas=[meta],
        )
        return True

    async def search_text(self, query: str, limit: int = 50) -> List[Dict]:
        """
        Текстовый поиск по базе знаний: подстрока в вопросе или ответе
        (регистронезависимо), с возвратом ID записей. Для админ-панели.

        Returns:
            Список словарей: id, question, answer, source, category, added_at.
        """
        needle = query.lower()
        data = self.collection.get(include=['documents', 'metadatas'])

        items = []
        for doc_id, doc, meta in zip(data['ids'], data['documents'], data['metadatas']):
            meta = meta or {}
            question = meta.get('question', '')
            answer = doc or ''
            if needle in question.lower() or needle in answer.lower():
                items.append({
                    'id': doc_id,
                    'question': question,
                    'answer': answer,
                    'source': meta.get('source', ''),
                    'category': meta.get('category', ''),
                    'added_at': meta.get('added_at', ''),
                })
                if len(items) >= limit:
                    break

        return items

    async def search_qa(self, query: str, limit: int = 20) -> List[Dict]:
        """
        Семантический поиск по базе знаний с возвратом ID записей (для админ-панели).

        Returns:
            Список словарей: id, question, answer, source, category, added_at, distance.
        """
        results = self.collection.query(query_texts=[query], n_results=limit)

        if not results['ids'] or not results['ids'][0]:
            return []

        items = []
        for doc_id, doc, meta, distance in zip(
                results['ids'][0],
                results['documents'][0],
                results['metadatas'][0],
                results['distances'][0],
        ):
            meta = meta or {}
            items.append({
                'id': doc_id,
                'question': meta.get('question', ''),
                'answer': doc or '',
                'source': meta.get('source', ''),
                'category': meta.get('category', ''),
                'added_at': meta.get('added_at', ''),
                'distance': distance,
            })

        return items

    async def load_from_json(self, json_file_path: str):
        """
        Загружает данные из JSON файла

        Args:
            json_file_path: Путь к JSON файлу с базой знаний
        """
        if not Path(json_file_path).exists():
            print(f"⚠️  Файл {json_file_path} не найден")
            return 0

        with open(json_file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        # Поддержка разных форматов JSON
        if isinstance(data, dict) and 'faq' in data:
            items = data['faq']
        elif isinstance(data, list):
            items = data
        else:
            raise ValueError("Неизвестный формат JSON")

        # Добавляем каждый вопрос-ответ
        for item in items:
            await self.add_qa_pair(
                question=item['question'],
                answer=item['answer'],
                category=QuestionCategory(item.get('category', QuestionCategory.GENERAL.value)),
                source=KnowledgeSource.INITIAL,
            )

        print(f"✅ Загружено {len(items)} записей из {json_file_path}")
        return len(items)

    async def clear_all(self):
        """Удаляет все данные из коллекции """
        self.client.delete_collection(name=self.__chromaDB_collection_name__)
        self.collection = self.client.create_collection(
            name=self.__chromaDB_collection_name__,
            embedding_function=self.embedding_fn
        )
        print("🗑️  База знаний очищена")