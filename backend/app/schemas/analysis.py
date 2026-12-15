"""Pydantic-схемы для запусков статического/ML-анализа и выявленных запахов кода."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AnalysisRunResponse(BaseModel):
    """Сводная информация о запуске анализа проекта."""

    id: str
    project_id: str
    status: str
    metrics_before: dict[str, Any] | None
    metrics_after: dict[str, Any] | None
    model_version: str | None
    started_at: datetime
    finished_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class FindingResponse(BaseModel):
    """Выявленный запах кода с вектором признаков и ML-оценкой приоритета."""

    id: str
    run_id: str
    file_path: str
    symbol_name: str
    start_line: int
    end_line: int
    smell_type: str
    feature_vector: dict[str, Any]
    ml_score: float
    priority: str

    model_config = ConfigDict(from_attributes=True)
