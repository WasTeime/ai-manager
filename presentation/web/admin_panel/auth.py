"""Авторизация админ-панели: вход по логину/паролю + JWT (HS256).

Поток: клиент шлёт логин/пароль на `POST /admin/login` → при совпадении
с `ADMIN_USERNAME`/`ADMIN_TOKEN` сервер выдаёт JWT, подписанный `JWT_SECRET`
(по умолчанию = `ADMIN_TOKEN`). Дальше токен передаётся в `Authorization: Bearer`,
живёт `JWT_TTL_HOURS` часов — повторно входить не нужно.

JWT реализован на stdlib (hmac/hashlib/base64), без внешних зависимостей.
"""

import base64
import hashlib
import hmac
import json
import time

from fastapi import HTTPException, Header

from config import settings


def _secret() -> bytes:
    """Ключ подписи JWT (JWT_SECRET, иначе ADMIN_TOKEN)."""
    return (settings.jwt_secret or settings.admin_token or "").encode()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(seg: str) -> bytes:
    return base64.urlsafe_b64decode(seg + "=" * (-len(seg) % 4))


def verify_credentials(username: str, password: str) -> bool:
    """Проверяет логин/пароль против ADMIN_USERNAME/ADMIN_TOKEN (constant-time)."""
    expected_password = settings.admin_token or ""
    if not expected_password:
        return False
    user_ok = hmac.compare_digest(username, settings.admin_username or "admin")
    pass_ok = hmac.compare_digest(password, expected_password)
    return user_ok and pass_ok


def create_token(username: str) -> str:
    """Создаёт подписанный JWT (HS256) со сроком жизни JWT_TTL_HOURS."""
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"sub": username, "exp": int(time.time()) + settings.jwt_ttl_hours * 3600}
    segment = (
        _b64url_encode(json.dumps(header, separators=(",", ":")).encode())
        + "."
        + _b64url_encode(json.dumps(payload, separators=(",", ":")).encode())
    )
    signature = _b64url_encode(hmac.new(_secret(), segment.encode(), hashlib.sha256).digest())
    return f"{segment}.{signature}"


def _token_valid(token: str) -> bool:
    """Проверяет подпись и срок действия JWT."""
    try:
        header_seg, payload_seg, signature_seg = token.split(".")
    except ValueError:
        return False

    expected = _b64url_encode(
        hmac.new(_secret(), f"{header_seg}.{payload_seg}".encode(), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(expected, signature_seg):
        return False

    try:
        payload = json.loads(_b64url_decode(payload_seg))
    except (ValueError, json.JSONDecodeError):
        return False

    return int(payload.get("exp", 0)) >= int(time.time())


def require_admin(authorization: str | None = Header(None)) -> None:
    """FastAPI-зависимость: пропускает запрос только с действительным JWT в Bearer."""
    if not _secret():
        raise HTTPException(
            status_code=503,
            detail="Авторизация не настроена: задайте ADMIN_TOKEN в .env",
        )

    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    if not token or not _token_valid(token):
        raise HTTPException(status_code=401, detail="Требуется вход")
