"""Сервис инференса ML-модели для приоритизации запахов кода.

Используется серверной частью (FastAPI) для расчёта вероятности необходимости
рефакторинга и категории приоритета. При отсутствии файла обученной модели
переключается на прозрачный пороговый fallback с явным флагом is_fallback=True.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from ml.features import FEATURE_COLUMNS


@dataclass
class PredictionResult:
    """Результат инференса для одного фрагмента кода."""

    ml_score: float
    priority: str
    model_version: str
    is_fallback: bool


class SmellPrioritizer:
    """Обёртка над обученным scikit-learn конвейером приоритизации запахов."""

    def __init__(
        self,
        model_path: Path = Path("ml/models/smell_prioritizer.joblib"),
        metadata_path: Path = Path("ml/models/model_metadata.json"),
    ) -> None:
        self.model_path = model_path
        self.metadata_path = metadata_path
        self.model: Any = None
        self.feature_columns: list[str] = list(FEATURE_COLUMNS)
        self.high_threshold: float = 0.70
        self.medium_threshold: float = 0.40
        self.model_version: str = "fallback-rules-1.0"
        self.is_fallback: bool = True
        self._load()

    def _load(self) -> None:
        """Загружает сериализованную модель и метаданные, если они доступны."""
        if not self.model_path.exists():
            return

        self.model = joblib.load(self.model_path)
        self.is_fallback = False
        self.model_version = "1.0.0"

        if self.metadata_path.exists():
            meta = json.loads(self.metadata_path.read_text(encoding="utf-8"))
            self.feature_columns = meta.get("feature_columns", list(FEATURE_COLUMNS))
            thresholds = meta.get("priority_thresholds", {})
            self.high_threshold = float(thresholds.get("high", 0.70))
            self.medium_threshold = float(thresholds.get("medium", 0.40))
            best_name = meta.get("best_model", "ml")
            ver = meta.get("model_version", "1.0.0")
            self.model_version = f"{best_name}-{ver}"

    def _score_to_priority(self, score: float) -> str:
        """Преобразует вероятность [0, 1] в категорию приоритета."""
        if score >= self.high_threshold:
            return "high"
        if score >= self.medium_threshold:
            return "medium"
        return "low"

    def _fallback_score(self, features: dict[str, float]) -> float:
        """Вычисляет детерминированную оценку приоритета без обученной модели."""
        cc = float(features.get("cyclomatic_complexity", 1.0))
        loc = float(features.get("loc", 1.0))
        nesting = float(features.get("max_nesting_depth", 0.0))
        raw = 0.4 * (cc / 12.0) + 0.35 * (loc / 60.0) + 0.25 * (nesting / 4.0)
        return round(max(0.0, min(1.0, raw)), 4)

    def predict_one(self, features: dict[str, float]) -> PredictionResult:
        """Оценивает приоритет рефакторинга для одного вектора признаков."""
        if self.model is None:
            score = self._fallback_score(features)
            return PredictionResult(
                ml_score=score,
                priority=self._score_to_priority(score),
                model_version=self.model_version,
                is_fallback=True,
            )

        # Формируем DataFrame в точном порядке признаков обучения
        row = {col: float(features.get(col, 0.0)) for col in self.feature_columns}
        df_row = pd.DataFrame([row], columns=self.feature_columns)
        prob = float(self.model.predict_proba(df_row)[0][1])
        score = round(prob, 4)

        return PredictionResult(
            ml_score=score,
            priority=self._score_to_priority(score),
            model_version=self.model_version,
            is_fallback=False,
        )
