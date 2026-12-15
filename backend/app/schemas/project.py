"""Pydantic-схемы для загрузки, импорта и отображения legacy-проектов."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProjectGitImportRequest(BaseModel):
    """Запрос на импорт публичного Git-репозитория по HTTPS URL."""

    name: str = Field(min_length=1, max_length=150)
    repo_url: str = Field(min_length=10, max_length=500)


class ProjectResponse(BaseModel):
    """Представление загруженного проекта в ответах REST API."""

    id: str
    owner_id: str
    name: str
    source_type: str
    source_url: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
