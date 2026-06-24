"""Извлечение текста из загруженных документов и разбиение на чанки.

Парсеры PDF/DOCX импортируются лениво — приложение стартует даже без них,
ошибка возникает только при попытке загрузить соответствующий формат.
"""

from pathlib import Path


def extract_text(file_bytes: bytes, filename: str) -> str:
    """Извлекает текст из файла по его расширению (PDF, DOCX, TXT/MD).

    Raises:
        ValueError: формат не поддерживается или текст не удалось извлечь.
        ImportError: не установлена библиотека для разбора формата.
    """
    suffix = Path(filename).suffix.lower()

    if suffix == ".pdf":
        text = _extract_pdf(file_bytes)
    elif suffix == ".docx":
        text = _extract_docx(file_bytes)
    elif suffix in (".txt", ".md"):
        text = file_bytes.decode("utf-8", errors="ignore")
    else:
        raise ValueError(f"Неподдерживаемый формат файла: {suffix or 'без расширения'}")

    text = text.strip()
    if not text:
        raise ValueError("Не удалось извлечь текст из документа (пустой результат)")
    return text


def _extract_pdf(file_bytes: bytes) -> str:
    """Извлекает текст из PDF через pypdf."""
    try:
        from pypdf import PdfReader
    except ImportError as e:
        raise ImportError("Для чтения PDF установите pypdf: pip install pypdf") from e

    import io

    reader = PdfReader(io.BytesIO(file_bytes))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _extract_docx(file_bytes: bytes) -> str:
    """Извлекает текст из DOCX через python-docx."""
    try:
        import docx
    except ImportError as e:
        raise ImportError("Для чтения DOCX установите python-docx: pip install python-docx") from e

    import io

    document = docx.Document(io.BytesIO(file_bytes))
    return "\n".join(p.text for p in document.paragraphs)


def chunk_text(text: str, size: int = 500, overlap: int = 50) -> list[str]:
    """Разбивает текст на перекрывающиеся чанки фиксированного размера (в символах).

    Args:
        text: Исходный текст.
        size: Размер чанка в символах.
        overlap: Перекрытие между соседними чанками в символах.

    Returns:
        Список непустых чанков.
    """
    text = text.strip()
    if not text:
        return []
    if overlap >= size:
        raise ValueError("chunk_overlap должен быть меньше chunk_size")

    step = size - overlap
    chunks = []
    for start in range(0, len(text), step):
        chunk = text[start:start + size].strip()
        if chunk:
            chunks.append(chunk)
    return chunks
