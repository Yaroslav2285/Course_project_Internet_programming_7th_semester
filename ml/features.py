"""Модуль извлечения статических признаков Python-кода для ML-модели.

Выполняет синтаксический разбор исходного кода исключительно через AST и Radon
без импорта и исполнения анализируемого кода.
"""

from __future__ import annotations

import ast
import hashlib
from dataclasses import asdict, dataclass
from pathlib import Path

from radon.complexity import cc_visit
from radon.metrics import mi_visit

# Список числовых признаков, подаваемых на вход ML-конвейеру (порядок фиксирован)
FEATURE_COLUMNS: list[str] = [
    "loc",
    "cyclomatic_complexity",
    "max_nesting_depth",
    "num_params",
    "num_returns",
    "num_branches",
    "num_local_vars",
    "num_calls",
    "has_docstring",
    "maintainability_index",
    "comment_ratio",
]


@dataclass
class FunctionFeatures:
    """Набор статических признаков и метаданных одной Python-функции."""

    project_id: str
    file_path: str
    symbol_name: str
    start_line: int
    end_line: int
    loc: int
    cyclomatic_complexity: int
    max_nesting_depth: int
    num_params: int
    num_returns: int
    num_branches: int
    num_local_vars: int
    num_calls: int
    has_docstring: int
    maintainability_index: float
    comment_ratio: float
    heuristic_label: int


def _compute_max_nesting(node: ast.AST, current_depth: int = 0) -> int:
    """Рекурсивно вычисляет максимальную глубину вложенности управляющих блоков."""
    nesting_nodes = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith)
    max_depth = current_depth

    for child in ast.iter_child_nodes(node):
        # Увеличиваем глубину только при входе в управляющую конструкцию
        next_depth = current_depth + 1 if isinstance(child, nesting_nodes) else current_depth
        child_max = _compute_max_nesting(child, next_depth)
        max_depth = max(max_depth, child_max)
    return max_depth


def _count_function_internals(func_node: ast.AST) -> tuple[int, int, int, int]:
    """Подсчитывает число return, ветвлений, локальных переменных и вызовов."""
    num_returns = 0
    num_branches = 0
    num_calls = 0
    local_vars = set()

    for node in ast.walk(func_node):
        if isinstance(node, ast.Return):
            num_returns += 1
        elif isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler)):
            num_branches += 1
        elif isinstance(node, ast.Call):
            num_calls += 1
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            local_vars.add(node.id)

    return num_returns, num_branches, len(local_vars), num_calls


def _has_unused_local_or_unreachable(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Проверяет наличие недостижимого кода после return/raise внутри функции."""
    for node in ast.walk(func_node):
        body = getattr(node, "body", None)
        if not isinstance(body, list):
            continue
        for stmt in body[:-1]:
            if isinstance(stmt, (ast.Return, ast.Raise)):
                return True
    return False


def _compute_subtree_hash(node: ast.AST) -> str:
    """Строит структурный хеш функции без привязки к номерам строк для поиска дублей."""
    dumped = ast.dump(node, include_attributes=False)
    return hashlib.sha256(dumped.encode("utf-8")).hexdigest()


def _compute_comment_ratio(source: str) -> float:
    """Вычисляет долю строк с комментариями относительно непустых строк файла."""
    lines = [line.strip() for line in source.splitlines() if line.strip()]
    if not lines:
        return 0.0
    comment_lines = sum(1 for line in lines if line.startswith("#"))
    return round(comment_lines / len(lines), 4)


def compute_heuristic_label(
    loc: int,
    cc: int,
    nesting: int,
    num_params: int,
    has_unreachable: bool,
    is_duplicate: bool,
    maintainability_index: float,
) -> int:
    """Формирует первичную эвристическую метку необходимости рефакторинга.

    Используется для начальной разметки открытых проектов (в отчёте честно
    указывается как эвристическая разметка, а не эталонная экспертная).
    """
    score = 0
    if loc >= 45:
        score += 2
    elif loc >= 30:
        score += 1

    if cc >= 10:
        score += 2
    elif cc >= 7:
        score += 1

    if nesting >= 4:
        score += 2
    elif nesting >= 3:
        score += 1

    if num_params >= 6:
        score += 2
    elif num_params >= 5:
        score += 1

    if has_unreachable:
        score += 1
    if is_duplicate:
        score += 1
    if maintainability_index < 65.0:
        score += 1

    # Фрагмент помечается как требующий рефакторинга при накоплении >= 3 баллов
    return 1 if score >= 3 else 0


def extract_features_from_source(
    source: str,
    project_id: str,
    file_path: str,
) -> list[FunctionFeatures]:
    """Извлекает статические признаки всех функций из исходного кода файла."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    # Вычисляем цикломатическую сложность и индекс сопровождаемости через Radon
    try:
        cc_blocks = cc_visit(source)
        mi_score = float(mi_visit(source, multi=True))
    except (SyntaxError, ValueError, TypeError, ZeroDivisionError):
        cc_blocks = []
        mi_score = 100.0

    # Индексируем сложность по (имя, начальная строка) для быстрого сопоставления
    cc_map = {(block.name, block.lineno): int(block.complexity) for block in cc_blocks}
    comment_ratio = _compute_comment_ratio(source)

    # Предварительно собираем структурные хеши функций файла для выявления дублей
    func_nodes = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    hashes = [_compute_subtree_hash(fn) for fn in func_nodes]
    hash_counts = {h: hashes.count(h) for h in set(hashes)}

    results: list[FunctionFeatures] = []
    for func_node, fn_hash in zip(func_nodes, hashes, strict=True):
        start_line = getattr(func_node, "lineno", 1)
        end_line = getattr(func_node, "end_lineno", start_line) or start_line
        loc = max(1, end_line - start_line + 1)

        # Учитываем позиционные, именованные, *args и **kwargs параметры
        args = func_node.args
        num_params = (
            len(args.posonlyargs)
            + len(args.args)
            + len(args.kwonlyargs)
            + (1 if args.vararg else 0)
            + (1 if args.kwarg else 0)
        )

        cc_val = cc_map.get((func_node.name, start_line), 1)
        max_nesting = _compute_max_nesting(func_node, 0)
        num_returns, num_branches, num_local_vars, num_calls = _count_function_internals(func_node)
        has_docstring = 1 if ast.get_docstring(func_node) else 0
        has_unreachable = _has_unused_local_or_unreachable(func_node)
        is_duplicate = hash_counts.get(fn_hash, 0) > 1 and loc >= 6

        label = compute_heuristic_label(
            loc=loc,
            cc=cc_val,
            nesting=max_nesting,
            num_params=num_params,
            has_unreachable=has_unreachable,
            is_duplicate=is_duplicate,
            maintainability_index=mi_score,
        )

        results.append(
            FunctionFeatures(
                project_id=project_id,
                file_path=file_path,
                symbol_name=func_node.name,
                start_line=start_line,
                end_line=end_line,
                loc=loc,
                cyclomatic_complexity=cc_val,
                max_nesting_depth=max_nesting,
                num_params=num_params,
                num_returns=num_returns,
                num_branches=num_branches,
                num_local_vars=num_local_vars,
                num_calls=num_calls,
                has_docstring=has_docstring,
                maintainability_index=round(mi_score, 2),
                comment_ratio=comment_ratio,
                heuristic_label=label,
            )
        )

    return results


def extract_features_from_file(path: Path, project_id: str, root: Path) -> list[dict]:
    """Читает Python-файл в UTF-8 и возвращает список словарей признаков."""
    try:
        source = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []

    rel_path = str(path.relative_to(root)).replace("\\", "/")
    features = extract_features_from_source(source, project_id=project_id, file_path=rel_path)
    return [asdict(item) for item in features]
