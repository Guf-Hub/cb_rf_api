import hmac
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from app.config import Settings

api_key_header = APIKeyHeader(
    name="X-API-Key", auto_error=False, description="Нужен, только если в .env задан API_KEYS"
)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def require_api_key(
    settings: Annotated[Settings, Depends(get_settings)],
    key: Annotated[str | None, Security(api_key_header)],
) -> None:
    """Пропускает всех, если API_KEYS пуст, иначе только запросы с известным ключом."""
    if not settings.api_keys:
        return
    # Сравниваем со всеми ключами за постоянное время, чтобы ключ нельзя было подобрать по таймингу.
    given = (key or "").encode()
    if not any([hmac.compare_digest(given, k.encode()) for k in settings.api_keys]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Нужен верный заголовок X-API-Key")
