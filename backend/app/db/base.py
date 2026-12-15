"""Базовый декларативный класс SQLAlchemy для всех ORM-моделей."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Корневой класс метаданных схемы базы данных."""
