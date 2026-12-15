"""Управление движком SQLAlchemy и фабрикой сессий БД."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.config import get_settings


def _build_engine():
    """Создаёт SQLAlchemy Engine с учётом особенностей SQLite и PostgreSQL."""
    settings = get_settings()
    connect_args = {}
    if settings.database_url.startswith("sqlite"):
        # Разрешаем использование SQLite-соединения из разных потоков FastAPI
        connect_args["check_same_thread"] = False
    return create_engine(settings.database_url, connect_args=connect_args, future=True)


engine = _build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


def get_db() -> Generator[Session, None, None]:
    """Зависимость FastAPI, предоставляющая транзакционную сессию БД."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
