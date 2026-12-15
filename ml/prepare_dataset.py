"""Скрипт сбора и подготовки обучающей выборки из Python-проектов.

Поддерживает два режима:
1) --source-dir <путь>: каждая поддиректория верхнего уровня считается отдельным
   проектом (project_id) для корректного группового разбиения без утечки данных.
2) --use-stdlib: использует пакеты стандартной библиотеки установленного Python
   как воспроизводимую открытую кодовую базу (лицензия PSF).
"""

from __future__ import annotations

import argparse
import sysconfig
from pathlib import Path

import pandas as pd

from ml.features import extract_features_from_file

# Директории, которые исключаются при обходе проектов
EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "test",
    "tests",
    "site-packages",
    "dist",
    "build",
}


def collect_from_directory(base_dir: Path, max_files_per_project: int = 200) -> list[dict]:
    """Обходит подпроекты в base_dir и извлекает признаки функций."""
    rows: list[dict] = []
    if not base_dir.exists():
        raise FileNotFoundError(f"Директория не найдена: {base_dir}")

    # Каждый подкаталог верхнего уровня трактуется как отдельный проект
    project_dirs = [p for p in sorted(base_dir.iterdir()) if p.is_dir() and p.name not in EXCLUDED_DIRS]

    # Если подкаталогов нет, трактуем сам base_dir как один проект
    if not project_dirs:
        project_dirs = [base_dir]

    for proj_dir in project_dirs:
        project_id = proj_dir.name
        file_count = 0

        for py_file in sorted(proj_dir.rglob("*.py")):
            # Пропускаем служебные и тестовые каталоги
            if any(part in EXCLUDED_DIRS for part in py_file.parts):
                continue

            rows.extend(extract_features_from_file(py_file, project_id=project_id, root=proj_dir))
            file_count += 1
            if file_count >= max_files_per_project:
                break

    return rows


def main() -> None:
    """Точка входа CLI для формирования CSV-датасета."""
    parser = argparse.ArgumentParser(description="Сбор и подготовка датасета запахов кода.")
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=None,
        help="Каталог с открытыми Python-репозиториями (каждая подпапка = проект).",
    )
    parser.add_argument(
        "--use-stdlib",
        action="store_true",
        help="Использовать пакеты стандартной библиотеки Python в качестве выборки.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("ml/data/processed/dataset.csv"),
        help="Путь для сохранения итогового CSV-файла.",
    )
    parser.add_argument(
        "--max-files-per-project",
        type=int,
        default=150,
        help="Максимум .py файлов на один проект.",
    )
    args = parser.parse_args()

    if args.use_stdlib:
        stdlib_path = Path(sysconfig.get_paths()["stdlib"])
        print(f"Сбор данных из стандартной библиотеки Python: {stdlib_path}")
        rows = collect_from_directory(stdlib_path, max_files_per_project=args.max_files_per_project)
    elif args.source_dir is not None:
        print(f"Сбор данных из каталога проектов: {args.source_dir}")
        rows = collect_from_directory(args.source_dir, max_files_per_project=args.max_files_per_project)
    else:
        raise ValueError("Необходимо указать --source-dir <путь> либо флаг --use-stdlib.")

    if not rows:
        raise RuntimeError("Не удалось извлечь ни одной функции. Проверьте входную директорию.")

    df = pd.DataFrame(rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.output, index=False, encoding="utf-8")

    # Выводим сводную статистику выборки для включения в отчёт
    n_projects = df["project_id"].nunique()
    n_samples = len(df)
    pos_count = int(df["heuristic_label"].sum())
    pos_ratio = pos_count / n_samples * 100.0

    print(f"Датасет сохранён: {args.output}")
    print(f"Проектов (групп): {n_projects}")
    print(f"Всего функций: {n_samples}")
    print(f"Положительный класс (требует рефакторинга): {pos_count} ({pos_ratio:.2f}%)")
    print(f"Отрицательный класс (норма): {n_samples - pos_count} ({100.0 - pos_ratio:.2f}%)")


if __name__ == "__main__":
    main()
