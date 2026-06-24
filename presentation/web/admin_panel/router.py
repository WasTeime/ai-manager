"""FastAPI-роутер админ-панели.

Страница `GET /admin/` отдаётся без токена (это лишь HTML+JS-оболочка без данных);
все эндпоинты с данными защищены зависимостью `require_admin` (см. auth.py).
Работает поверх общих доменных сервисов из `get_services()`.
"""

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from config import settings
from data_layer.database.init_db import reset_database
from domain.entities.enums import KnowledgeSource
from domain.services.business_context_service import PROFILE_FIELDS
from presentation.web.dependencies import get_services
from presentation.web.admin_panel.auth import require_admin, verify_credentials, create_token
from presentation.web.admin_panel.document_utils import extract_text, chunk_text

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


class QAPayload(BaseModel):
    """Тело запроса для создания/изменения записи базы знаний."""
    question: str
    answer: str


class LoginPayload(BaseModel):
    """Тело запроса входа в админ-панель."""
    username: str
    password: str


class ProfilePayload(BaseModel):
    """Тело запроса сохранения профиля компании (контекст бизнеса)."""
    profile: dict


class BotTokenPayload(BaseModel):
    """Тело запроса сохранения токена Telegram-бота."""
    token: str


class ManagerPayload(BaseModel):
    """Тело запроса добавления менеджера: ID и/или @username."""
    id: int | None = None
    username: str | None = None


class ContextMessage(BaseModel):
    """Одно сообщение диалога сбора контекста."""
    role: str
    content: str


class ContextChatPayload(BaseModel):
    """История диалога владельца с ИИ-консультантом по контексту.

    `analysis` — последний отчёт анализа базы (необязателен): если задан, ИИ ведёт
    разговор от выявленных пробелов.
    """
    messages: list[ContextMessage] = []
    analysis: str | None = None


class ApplyDraftsPayload(BaseModel):
    """Черновики, подтверждённые владельцем: пары Q&A и/или поля профиля."""
    qa: list[QAPayload] = []
    profile: dict = {}
    variants: bool = True  # доп. формулировки вопросов для лучшего поиска


@router.post("/login")
async def login(payload: LoginPayload) -> dict:
    """Проверяет логин/пароль и выдаёт JWT."""
    if not verify_credentials(payload.username, payload.password):
        raise HTTPException(status_code=401, detail="Неверный логин или пароль")
    return {"token": create_token(payload.username)}

_STATIC_DIR = Path(__file__).parent / "static"


@router.get("/", response_class=HTMLResponse)
async def admin_page() -> str:
    """HTML-страница админ-панели (оболочка без данных)."""
    return (_STATIC_DIR / "admin.html").read_text(encoding="utf-8")


@router.get("/stats", dependencies=[Depends(require_admin)])
async def get_stats(services: dict = Depends(get_services)) -> dict:
    """Сводная статистика бота."""
    return await services["statistics_repo"].get_statistics()


def _mask_token(token: str) -> str:
    """Маскирует токен для показа в UI: видны только последние 4 символа."""
    token = (token or "").strip()
    if not token:
        return ""
    return "•" * max(4, len(token) - 4) + token[-4:]


@router.get("/settings", dependencies=[Depends(require_admin)])
async def get_bot_settings(services: dict = Depends(get_services)) -> dict:
    """Статус токена Telegram-бота: задан ли он, откуда и маскированное значение."""
    panel_token = await services["bot_settings_store"].get_token()
    env_token = settings.telegram_bot_token
    effective = panel_token or env_token
    return {
        "configured": bool(effective),
        "source": "panel" if panel_token else ("env" if env_token else None),
        "masked": _mask_token(effective or ""),
        "token": effective or "",  # для подстановки в поле (админ уже авторизован)
    }


@router.put("/settings/token", dependencies=[Depends(require_admin)])
async def set_bot_token(payload: BotTokenPayload, services: dict = Depends(get_services)) -> dict:
    """Сохраняет токен Telegram-бота. Применится после перезапуска приложения."""
    token = payload.token.strip()
    # Базовая проверка формата токена Telegram: "<digits>:<35+ символов>".
    if ":" not in token or not token.split(":", 1)[0].isdigit() or len(token) < 20:
        raise HTTPException(status_code=400, detail="Похоже, это не токен Telegram-бота")
    await services["bot_settings_store"].set_token(token)
    logger.info("Токен Telegram-бота обновлён через админ-панель")
    return {"status": "ok", "masked": _mask_token(token)}


@router.post("/reset-db", dependencies=[Depends(require_admin)])
async def reset_db() -> dict:
    """Полный сброс БД (сообщения, эскалации, заявки, пользователи) — как при первом запуске.

    Базу знаний (ChromaDB) и настройки бота не трогает.
    """
    await reset_database(settings.db_path)
    logger.warning("База данных сброшена через админ-панель")
    return {"status": "ok"}


@router.get("/managers", dependencies=[Depends(require_admin)])
async def list_managers(services: dict = Depends(get_services)) -> dict:
    """Все менеджеры: добавленные через панель + заданные в .env (MANAGER_IDS)."""
    panel = await services["bot_settings_store"].get_managers()
    panel_ids = {m.get("id") for m in panel if m.get("id")}
    result = [{**m, "source": "panel"} for m in panel]
    for mid in settings.manager_ids:
        if mid not in panel_ids:
            result.append({"id": mid, "username": None, "source": "env"})
    return {"managers": result}


@router.post("/managers", dependencies=[Depends(require_admin)])
async def add_manager(payload: ManagerPayload, services: dict = Depends(get_services)) -> dict:
    """Добавляет менеджера по числовому ID или @username."""
    username = (payload.username or "").lstrip("@").strip()
    if not payload.id and not username:
        raise HTTPException(status_code=400, detail="Укажите ID или @username")
    await services["bot_settings_store"].add_manager(manager_id=payload.id, username=username or None)
    return {"managers": await services["bot_settings_store"].get_managers()}


@router.delete("/managers", dependencies=[Depends(require_admin)])
async def remove_manager(
    id: int | None = Query(None),
    username: str | None = Query(None),
    services: dict = Depends(get_services),
) -> dict:
    """Удаляет менеджера по ID или @username."""
    await services["bot_settings_store"].remove_manager(manager_id=id, username=username)
    return {"managers": await services["bot_settings_store"].get_managers()}


@router.get("/escalations", dependencies=[Depends(require_admin)])
async def list_escalations(services: dict = Depends(get_services)) -> dict:
    """Вопросы, ожидающие ответа менеджера (нерешённые эскалации)."""
    items = await services["escalation_service"].get_pending_escalations()
    return {"items": items}


@router.delete("/escalations/{escalation_id}", dependencies=[Depends(require_admin)])
async def delete_escalation(escalation_id: int, services: dict = Depends(get_services)) -> dict:
    """Удаляет эскалацию (нерелевантный вопрос) из списка ожидания."""
    await services["escalation_service"].delete_escalation(escalation_id)
    return {"deleted": escalation_id}


@router.get("/knowledge", dependencies=[Depends(require_admin)])
async def list_knowledge(
    q: str | None = Query(None, description="Поисковый запрос; если задан — поиск"),
    mode: str = Query("text", description="Режим поиска: text (подстрока) или semantic (по смыслу)"),
    source: str | None = Query(None, description="Фильтр по источнику: initial/manager/manual/document"),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    services: dict = Depends(get_services),
) -> dict:
    """Список записей с пагинацией либо поиск (текстовый/семантический), если задан `q`.
    `source` дополнительно фильтрует выдачу по источнику записи."""
    knowledge_repo = services["knowledge_repo"]

    if q and q.strip():
        if mode == "semantic":
            items = await knowledge_repo.search_qa(q.strip(), limit=limit)
        else:
            items = await knowledge_repo.search_text(q.strip(), limit=limit)
        if source:
            items = [it for it in items if it.get("source") == source]
        return {"items": items, "total": len(items), "query": q.strip(), "mode": mode}

    items = await knowledge_repo.get_all_qa(offset=offset, limit=limit, source=source)
    total = await knowledge_repo.get_count(source=source)
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.post("/knowledge", dependencies=[Depends(require_admin)])
async def add_knowledge(payload: QAPayload, services: dict = Depends(get_services)) -> dict:
    """Ручное добавление одной пары вопрос-ответ в базу знаний."""
    question = payload.question.strip()
    answer = payload.answer.strip()
    if not question or not answer:
        raise HTTPException(status_code=400, detail="Вопрос и ответ не могут быть пустыми")

    await services["knowledge_repo"].add_qa_pair(
        question=question,
        answer=answer,
        source=KnowledgeSource.MANUAL,
    )
    logger.info("Запись базы знаний добавлена вручную", extra={"question": question[:100]})
    return {"status": "ok"}


@router.put("/knowledge/{doc_id}", dependencies=[Depends(require_admin)])
async def edit_knowledge(
    doc_id: str,
    payload: QAPayload,
    services: dict = Depends(get_services),
) -> dict:
    """Изменение существующей записи базы знаний."""
    question = payload.question.strip()
    answer = payload.answer.strip()
    if not question or not answer:
        raise HTTPException(status_code=400, detail="Вопрос и ответ не могут быть пустыми")

    found = await services["knowledge_repo"].update_qa(doc_id, question, answer)
    if not found:
        raise HTTPException(status_code=404, detail="Запись не найдена")

    logger.info("Запись базы знаний изменена", extra={"doc_id": doc_id})
    return {"status": "ok", "id": doc_id}


@router.post("/upload", dependencies=[Depends(require_admin)])
async def upload_document(
    file: UploadFile = File(...),
    services: dict = Depends(get_services),
) -> dict:
    """Загрузка документа (PDF/DOCX/TXT): извлечение текста → чанкинг → база знаний."""
    file_bytes = await file.read()

    try:
        text = extract_text(file_bytes, file.filename or "")
        chunks = chunk_text(text, size=settings.chunk_size, overlap=settings.chunk_overlap)
    except (ValueError, ImportError) as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not chunks:
        raise HTTPException(status_code=400, detail="Документ не содержит текста для индексации")

    knowledge_repo = services["knowledge_repo"]
    for chunk in chunks:
        await knowledge_repo.add_qa_pair(
            question=chunk[:100],
            answer=chunk,
            source=KnowledgeSource.DOCUMENT,
        )

    logger.info(
        "Документ загружен в базу знаний",
        extra={"filename": file.filename, "chunks_added": len(chunks)},
    )
    return {"filename": file.filename, "chunks_added": len(chunks)}


@router.post("/knowledge/enrich", dependencies=[Depends(require_admin)])
async def enrich_knowledge(services: dict = Depends(get_services)) -> dict:
    """Улучшает базу знаний: добавляет к существующим вопросам альтернативные формулировки.

    Идёт по «настоящим» записям (кроме уже сгенерированных), генерирует перефразировки
    вопроса и добавляет их с источником GENERATED. Дубли (уже существующие вопросы)
    пропускает, поэтому повторный запуск не плодит копии.
    """
    knowledge_repo = services["knowledge_repo"]
    context_service = services["business_context_service"]

    items = await knowledge_repo.get_all_qa(offset=0, limit=2000)
    existing = {(it.get("question") or "").strip().lower() for it in items if it.get("question")}

    processed = 0
    added = 0
    for it in items:
        if it.get("source") == KnowledgeSource.GENERATED.value:
            continue  # не перефразируем уже сгенерированные варианты
        question = (it.get("question") or "").strip()
        answer = (it.get("answer") or "").strip()
        if not question or not answer:
            continue
        processed += 1
        for variant in await context_service.question_variants(question, answer):
            key = variant.strip().lower()
            if not key or key in existing:
                continue
            existing.add(key)
            await knowledge_repo.add_qa_pair(
                question=variant,
                answer=answer,
                source=KnowledgeSource.GENERATED,
            )
            added += 1

    logger.info("База знаний улучшена", extra={"processed": processed, "added": added})
    return {"processed": processed, "added": added}


@router.delete("/knowledge/{doc_id}", dependencies=[Depends(require_admin)])
async def delete_knowledge(doc_id: str, services: dict = Depends(get_services)) -> dict:
    """Удаление записи базы знаний по ID."""
    await services["knowledge_repo"].delete_qa(doc_id)
    logger.info("Запись базы знаний удалена", extra={"doc_id": doc_id})
    return {"deleted": doc_id}


# ==================== КОНТЕКСТ КОМПАНИИ (диалог владельца с ИИ) ====================


@router.get("/context/profile", dependencies=[Depends(require_admin)])
async def get_business_profile(services: dict = Depends(get_services)) -> dict:
    """Текущий профиль компании (контекст бизнеса) + список допустимых полей."""
    profile = await services["business_profile_repo"].get_profile()
    return {"profile": profile, "fields": list(PROFILE_FIELDS)}


@router.put("/context/profile", dependencies=[Depends(require_admin)])
async def save_business_profile(payload: ProfilePayload, services: dict = Depends(get_services)) -> dict:
    """Полностью заменяет профиль компании (только известные непустые поля)."""
    profile = {
        k: str(v).strip()
        for k, v in payload.profile.items()
        if k in PROFILE_FIELDS and str(v).strip()
    }
    await services["business_profile_repo"].save_profile(profile)
    logger.info("Профиль компании сохранён из админки", extra={"fields": list(profile.keys())})
    return {"status": "ok", "profile": profile}


@router.get("/context/analyze", dependencies=[Depends(require_admin)])
async def analyze_context(services: dict = Depends(get_services)) -> dict:
    """Анализ полноты контекста: что уже закрыто, чего не хватает, что спросить дальше."""
    report = await services["business_context_service"].analyze()
    return {"report": report}


@router.post("/context/chat", dependencies=[Depends(require_admin)])
async def context_chat(payload: ContextChatPayload, services: dict = Depends(get_services)) -> dict:
    """Диалог владельца с ИИ-консультантом. Возвращает {reply, drafts}."""
    messages = [{"role": m.role, "content": m.content} for m in payload.messages]
    return await services["business_context_service"].chat(messages, analysis=payload.analysis)


@router.post("/context/apply", dependencies=[Depends(require_admin)])
async def apply_context_drafts(payload: ApplyDraftsPayload, services: dict = Depends(get_services)) -> dict:
    """Подтверждение черновиков владельцем: Q&A → база знаний, поля → профиль компании."""
    knowledge_repo = services["knowledge_repo"]
    context_service = services["business_context_service"]
    added = 0
    variants_added = 0
    for item in payload.qa:
        question = item.question.strip()
        answer = item.answer.strip()
        if not question or not answer:
            continue
        await knowledge_repo.add_qa_pair(
            question=question,
            answer=answer,
            source=KnowledgeSource.MANUAL,
        )
        added += 1
        # Доп. формулировки того же вопроса — чтобы бот находил ответ при разных запросах.
        if payload.variants:
            for variant in await context_service.question_variants(question, answer):
                await knowledge_repo.add_qa_pair(
                    question=variant,
                    answer=answer,
                    source=KnowledgeSource.GENERATED,
                )
                variants_added += 1

    profile_updates = {
        k: str(v).strip()
        for k, v in payload.profile.items()
        if k in PROFILE_FIELDS and str(v).strip()
    }
    if profile_updates:
        profile_repo = services["business_profile_repo"]
        current = await profile_repo.get_profile()
        current.update(profile_updates)
        await profile_repo.save_profile(current)

    logger.info(
        "Черновики контекста применены",
        extra={"qa_added": added, "variants_added": variants_added,
               "profile_fields": list(profile_updates.keys())},
    )
    return {"qa_added": added, "variants_added": variants_added, "profile_updated": profile_updates}
