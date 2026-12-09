from typing import Annotated, Any

from pydantic import BeforeValidator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _split_comma(value: Any) -> Any:
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return value


CommaSeparated = Annotated[list[str], NoDecode, BeforeValidator(_split_comma)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Ключи доступа через запятую (заголовок X-API-Key). Пусто — API открыт всем.
    api_keys: CommaSeparated = []
    cors_origins: CommaSeparated = []

    cbr_base_url: str = "https://www.cbr.ru/scripts/"
    cbr_timeout: float = 10.0
