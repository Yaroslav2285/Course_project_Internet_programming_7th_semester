"""Pydantic-схемы для запусков анализа, выявленных запахов кода и diff-патчей."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class PatchResponse(BaseModel):
    """Предложение по автоматическому рефакторингу в формате unified diff."""

    id: str
    finding_id: str
    refactoring_type: str
    unified_diff: str
    status: str
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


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
    """Выявленный запах кода с вектором признаков, ML-оценкой и опциональным патчем."""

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
    patch: PatchResponse | None = None

    model_config = ConfigDict(from_attributes=True)


class VerificationLogResponse(BaseModel):
    """Запись журнала изолированной верификации патча в песочнице."""

    id: str
    patch_id: str
    sandbox_status: str
    exit_code: int
    duration_ms: int
    output_log: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PatchApplyResponse(BaseModel):
    """Результат применения и верификации патча (включая возможный откат)."""

    patch: PatchResponse
    verification: VerificationLogResponse
    metrics_after: dict[str, Any] | None = None
