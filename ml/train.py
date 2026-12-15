"""Скрипт обучения, кросс-валидации и оценки ML-моделей приоритизации запахов кода.

Гарантирует воспроизводимость (RANDOM_STATE = 42) и отсутствие утечки данных
за счёт разбиения выборки строго по проектам (GroupShuffleSplit / GroupKFold).
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.model_selection import GridSearchCV, GroupKFold, GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ml.features import FEATURE_COLUMNS

RANDOM_STATE = 42
MODEL_VERSION = "1.0.0"


def evaluate_rule_baseline(df_test: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Вычисляет предсказания простого порогового базового алгоритма (baseline).

    Правило: функция требует рефакторинга, если CC >= 10 или LOC >= 50.
    """
    y_pred = ((df_test["cyclomatic_complexity"] >= 10) | (df_test["loc"] >= 50)).astype(int).to_numpy()
    # Непрерывный скор для ROC/PR строится как нормированная сумма двух метрик
    raw_score = (df_test["cyclomatic_complexity"] / 10.0 + df_test["loc"] / 50.0) / 2.0
    y_prob = np.clip(raw_score.to_numpy(), 0.0, 1.0)
    return y_pred, y_prob


def compute_metrics(y_true: np.ndarray, y_pred: np.ndarray, y_prob: np.ndarray) -> dict[str, Any]:
    """Рассчитывает стандартный набор метрик качества бинарной классификации."""
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    return {
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, y_prob)), 4),
        "pr_auc": round(float(average_precision_score(y_true, y_prob)), 4),
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp),
    }


def save_roc_pr_plot(
    y_test: np.ndarray,
    curves: dict[str, np.ndarray],
    output_path: Path,
) -> None:
    """Строит и сохраняет графики ROC- и PR-кривых для всех моделей."""
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    for name, y_prob in curves.items():
        fpr, tpr, _ = roc_curve(y_test, y_prob)
        roc_val = roc_auc_score(y_test, y_prob)
        axes[0].plot(fpr, tpr, label=f"{name} (AUC={roc_val:.3f})")

        prec, rec, _ = precision_recall_curve(y_test, y_prob)
        pr_val = average_precision_score(y_test, y_prob)
        axes[1].plot(rec, prec, label=f"{name} (AP={pr_val:.3f})")

    axes[0].plot([0, 1], [0, 1], linestyle="--", color="gray", label="Случайная модель")
    axes[0].set_title("ROC-кривые на отложенной выборке")
    axes[0].set_xlabel("False Positive Rate")
    axes[0].set_ylabel("True Positive Rate")
    axes[0].legend(loc="lower right")
    axes[0].grid(alpha=0.3)

    axes[1].set_title("Precision-Recall кривые на отложенной выборке")
    axes[1].set_xlabel("Recall")
    axes[1].set_ylabel("Precision")
    axes[1].legend(loc="lower left")
    axes[1].grid(alpha=0.3)

    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def save_feature_importance_plot(
    best_model: Pipeline,
    x_test: pd.DataFrame,
    y_test: np.ndarray,
    output_path: Path,
) -> dict[str, float]:
    """Вычисляет permutation importance лучшей модели и сохраняет диаграмму."""
    perm = permutation_importance(
        best_model,
        x_test,
        y_test,
        n_repeats=10,
        random_state=RANDOM_STATE,
        scoring="f1",
    )
    importances = pd.Series(perm.importances_mean, index=FEATURE_COLUMNS).sort_values(ascending=True)

    fig, ax = plt.subplots(figsize=(8, 5))
    importances.plot(kind="barh", ax=ax, color="#2563eb")
    ax.set_title("Важность признаков лучшей модели (Permutation Importance, F1)")
    ax.set_xlabel("Снижение F1 при перемешивании признака")
    ax.grid(axis="x", alpha=0.3)

    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=150)
    plt.close(fig)

    return {k: round(float(v), 4) for k, v in importances.items()}


def main() -> None:
    """Точка входа CLI для обучения и оценки моделей."""
    parser = argparse.ArgumentParser(description="Обучение и оценка ML-моделей.")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path("ml/data/processed/dataset.csv"),
        help="Путь к подготовленному CSV-датасету.",
    )
    parser.add_argument(
        "--label-column",
        type=str,
        default="heuristic_label",
        help="Целевая колонка (heuristic_label или expert_label).",
    )
    parser.add_argument(
        "--model-dir",
        type=Path,
        default=Path("ml/models"),
        help="Каталог для сохранения обученной модели и метаданных.",
    )
    parser.add_argument(
        "--artifacts-dir",
        type=Path,
        default=Path("ml/artifacts"),
        help="Каталог для сохранения графиков и таблиц метрик.",
    )
    args = parser.parse_args()

    df = pd.read_csv(args.dataset)
    if args.label_column not in df.columns:
        raise ValueError(f"Целевая колонка '{args.label_column}' отсутствует в датасете.")

    # Групповое разбиение по проектам (80% train / 20% holdout test) без утечки данных
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=RANDOM_STATE)
    train_idx, test_idx = next(splitter.split(df, df[args.label_column], groups=df["project_id"]))

    df_train = df.iloc[train_idx].reset_index(drop=True)
    df_test = df.iloc[test_idx].reset_index(drop=True)

    x_train = df_train[FEATURE_COLUMNS]
    y_train = df_train[args.label_column].astype(int).to_numpy()
    groups_train = df_train["project_id"]

    x_test = df_test[FEATURE_COLUMNS]
    y_test = df_test[args.label_column].astype(int).to_numpy()

    print(
        f"Разбиение по проектам: train={len(df_train)} ({df_train['project_id'].nunique()} проектов), "
        f"test={len(df_test)} ({df_test['project_id'].nunique()} проектов)"
    )

    # Оценка порогового базового алгоритма
    results_summary = []
    curves: dict[str, np.ndarray] = {}

    base_pred, base_prob = evaluate_rule_baseline(df_test)
    base_metrics = compute_metrics(y_test, base_pred, base_prob)
    results_summary.append({"model": "RuleBaseline (CC>=10 | LOC>=50)", "cv_f1": None, **base_metrics})
    curves["RuleBaseline"] = base_prob

    # Определяем модели и сетки гиперпараметров для GroupKFold кросс-валидации
    n_splits = min(5, max(2, int(groups_train.nunique())))
    cv = GroupKFold(n_splits=n_splits)

    candidates = {
        "LogisticRegression": (
            Pipeline(
                [
                    ("scaler", StandardScaler()),
                    (
                        "clf",
                        LogisticRegression(
                            class_weight="balanced",
                            max_iter=1000,
                            random_state=RANDOM_STATE,
                        ),
                    ),
                ]
            ),
            {"clf__C": [0.1, 1.0, 10.0]},
        ),
        "RandomForest": (
            Pipeline(
                [
                    ("scaler", StandardScaler()),
                    (
                        "clf",
                        RandomForestClassifier(
                            class_weight="balanced",
                            random_state=RANDOM_STATE,
                            n_jobs=-1,
                        ),
                    ),
                ]
            ),
            {"clf__n_estimators": [100, 200], "clf__max_depth": [6, 12, None]},
        ),
        "HistGradientBoosting": (
            Pipeline(
                [
                    ("scaler", StandardScaler()),
                    (
                        "clf",
                        HistGradientBoostingClassifier(
                            class_weight="balanced",
                            random_state=RANDOM_STATE,
                        ),
                    ),
                ]
            ),
            {"clf__max_depth": [4, 8], "clf__learning_rate": [0.05, 0.1]},
        ),
    }

    best_name = ""
    best_cv_f1 = -1.0
    best_estimator: Pipeline | None = None
    best_params: dict[str, Any] = {}

    for name, (pipeline, param_grid) in candidates.items():
        grid = GridSearchCV(
            estimator=pipeline,
            param_grid=param_grid,
            scoring="f1",
            cv=cv,
            n_jobs=-1,
        )
        grid.fit(x_train, y_train, groups=groups_train)

        model = grid.best_estimator_
        y_pred = model.predict(x_test)
        y_prob = model.predict_proba(x_test)[:, 1]
        metrics = compute_metrics(y_test, y_pred, y_prob)

        results_summary.append(
            {
                "model": name,
                "cv_f1": round(float(grid.best_score_), 4),
                **metrics,
            }
        )
        curves[name] = y_prob

        if float(grid.best_score_) > best_cv_f1:
            best_cv_f1 = float(grid.best_score_)
            best_name = name
            best_estimator = model
            best_params = grid.best_params_

    assert best_estimator is not None

    # Сохраняем таблицу результатов и графики
    args.artifacts_dir.mkdir(parents=True, exist_ok=True)
    summary_df = pd.DataFrame(results_summary)
    summary_csv = args.artifacts_dir / "metrics_summary.csv"
    summary_df.to_csv(summary_csv, index=False, encoding="utf-8")

    save_roc_pr_plot(y_test, curves, args.artifacts_dir / "roc_pr_curves.png")
    feat_imp = save_feature_importance_plot(
        best_estimator,
        x_test,
        y_test,
        args.artifacts_dir / "feature_importance.png",
    )

    # Сохраняем лучшую модель и метаданные воспроизводимости
    args.model_dir.mkdir(parents=True, exist_ok=True)
    model_path = args.model_dir / "smell_prioritizer.joblib"
    joblib.dump(best_estimator, model_path)

    metadata = {
        "model_version": MODEL_VERSION,
        "best_model": best_name,
        "best_params": best_params,
        "best_cv_f1": round(best_cv_f1, 4),
        "random_state": RANDOM_STATE,
        "label_column": args.label_column,
        "feature_columns": FEATURE_COLUMNS,
        "priority_thresholds": {"high": 0.70, "medium": 0.40},
        "trained_at_utc": datetime.now(UTC).isoformat(),
        "train_samples": len(df_train),
        "test_samples": len(df_test),
        "feature_importance": feat_imp,
        "test_metrics": results_summary,
    }
    metadata_path = args.model_dir / "model_metadata.json"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\nСводная таблица метрик на отложенной выборке:")
    print(summary_df.to_string(index=False))
    print(f"\nЛучшая модель: {best_name} (CV F1 = {best_cv_f1:.4f})")
    print(f"Модель сохранена: {model_path}")
    print(f"Графики и таблицы сохранены в: {args.artifacts_dir}")


if __name__ == "__main__":
    main()
