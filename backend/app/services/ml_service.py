"""Сервис интеграции ML-инференса в серверную часть FastAPI.

Загружает обученную модель SmellPrioritizer один раз (кешируется через lru_cache)
и предоставляет единый интерфейс оценки приоритета для выявленных запахов кода.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from ml.inference import PredictionResult, SmellPrioritizer


@lru_cache
def get_ml_prioritizer(
    model_path: str = "ml/models/smell_prioritizer.joblib",
    metadata_path: str = "ml/models/model_metadata.json",
) -> SmellPrioritizer:
    """Возвращает кешированный экземпляр ML-классификатора запахов кода."""
    return SmellPrioritizer(
        model_path=Path(model_path),
        metadata_path=Path(metadata_path),
    )


def score_feature_vector(feature_vector: dict[str, float]) -> PredictionResult:
    """Оценивает вектор из 11 статических признаков и возвращает ml_score и priority."""
    prioritizer = get_ml_prioritizer()
    return prioritizer.predict_one(feature_vector)
