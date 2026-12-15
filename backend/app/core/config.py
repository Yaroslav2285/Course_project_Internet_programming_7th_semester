"""Модуль конфигурации серверного приложения.

Загружает параметры работы, подключения к БД и настройки безопасности
исключительно из переменных окружения (.env), без хранения секретов в коде.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Централизованные настройки FastAPI-приложения."""

    app_name: str = "Legacy Code Refactoring System"
    app_env: str = "development"
    debug: bool = False

    # Параметры JWT (обязательно переопределить в рабочем .env)
    jwt_secret_key: str = "dev-only-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60

    # Строка подключения к PostgreSQL (в локальных тестах заменяется на SQLite)
    database_url: str = "sqlite:///./dev_local.db"
    redis_url: str = "redis://redis:6379/0"

    # Ограничения безопасности загрузки и песочницы
    storage_dir: Path = Path("storage/projects")
    max_upload_size_mb: int = 20
    sandbox_image: str = "kr-sandbox:1.0"
    sandbox_use_redis_worker: bool = False
    sandbox_timeout_seconds: int = 60
    sandbox_memory_limit: str = "512m"
    sandbox_cpu_limit: str = "1.0"

    # Ограничение частоты попыток входа (защита от подбора паролей)
    login_rate_limit_max_attempts: int = 10
    login_rate_limit_window_seconds: int = 60

    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Возвращает кешированный экземпляр настроек приложения."""
    return Settings()
