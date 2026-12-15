"""Модуль статического анализа Python-проектов (AST + Radon).

Выполняет разбор исходного кода и расчёт метрик строго без импорта и исполнения
анализируемого кода (требования FR-03, FR-04, NFR-02). Обнаруживает 6 видов
запахов кода и формирует вектор из 11 числовых признаков для ML-инференса.
"""

from __future__ import annotations

import ast
import hashlib
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from radon.complexity import cc_visit
from radon.metrics import mi_visit

# Пороговые значения правил первичного выявления запахов кода
LONG_METHOD_LOC_THRESHOLD = 40
LONG_METHOD_CC_THRESHOLD = 10
GOD_CLASS_METHODS_THRESHOLD = 10
GOD_CLASS_LOC_THRESHOLD = 150
LONG_PARAM_LIST_THRESHOLD = 6
DEEP_NESTING_THRESHOLD = 4
DUPLICATE_MIN_LOC = 6

EXCLUDED_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache"}


@dataclass
class FindingCandidate:
    """Обнаруженный запах кода с координатами и вектором признаков для ML."""

    file_path: str
    symbol_name: str
    start_line: int
    end_line: int
    smell_type: str
    description: str
    feature_vector: dict[str, float]


@dataclass
class ProjectAnalysisReport:
    """Сводный результат статического анализа всего проекта."""

    metrics_summary: dict[str, Any]
    findings: list[FindingCandidate] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Преобразует отчёт в сериализуемый словарь."""
        return {
            "metrics_summary": self.metrics_summary,
            "findings": [asdict(f) for f in self.findings],
            "warnings": self.warnings,
        }


def _compute_max_nesting(node: ast.AST, depth: int = 0) -> int:
    """Рекурсивно вычисляет максимальную глубину вложенности управляющих блоков."""
    nesting_types = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith)
    max_depth = depth
    for child in ast.iter_child_nodes(node):
        next_depth = depth + 1 if isinstance(child, nesting_types) else depth
        max_depth = max(max_depth, _compute_max_nesting(child, next_depth))
    return max_depth


def _count_function_internals(func_node: ast.AST) -> tuple[int, int, int, int]:
    """Подсчитывает число return, ветвлений, локальных переменных и вызовов."""
    num_returns = 0
    num_branches = 0
    num_calls = 0
    local_vars: set[str] = set()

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


def _compute_comment_ratio(source: str) -> float:
    """Вычисляет долю строк с комментариями среди непустых строк файла."""
    lines = [line.strip() for line in source.splitlines() if line.strip()]
    if not lines:
        return 0.0
    comments = sum(1 for line in lines if line.startswith("#"))
    return round(comments / len(lines), 4)


def _count_effective_params(func_node: ast.FunctionDef | ast.AsyncFunctionDef, is_method: bool) -> int:
    """Считает параметры функции, исключая self/cls для методов класса."""
    args = func_node.args
    all_args = list(args.posonlyargs) + list(args.args)
    if is_method and all_args and all_args[0].arg in {"self", "cls"}:
        all_args = all_args[1:]
    return (
        len(all_args)
        + len(args.kwonlyargs)
        + (1 if args.vararg else 0)
        + (1 if args.kwarg else 0)
    )


def _find_unused_imports(tree: ast.Module) -> list[tuple[str, int]]:
    """Находит импортированные имена, которые не используются в теле модуля."""
    imported: list[tuple[str, int]] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound_name = alias.asname or alias.name.split(".")[0]
                imported.append((bound_name, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            # Игнорируем __future__ и wildcard-импорты
            if node.module == "__future__":
                continue
            for alias in node.names:
                if alias.name == "*":
                    continue
                bound_name = alias.asname or alias.name
                imported.append((bound_name, node.lineno))

    # Собираем все используемые имена (ast.Name в контексте Load и аннотации)
    used_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            used_names.add(node.id)

    return [(name, lineno) for name, lineno in imported if name not in used_names]


def _find_unreachable_lines(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[int]:
    """Находит номера строк недостижимого кода после return/raise/break/continue."""
    unreachable: list[int] = []
    for node in ast.walk(func_node):
        body = getattr(node, "body", None)
        if not isinstance(body, list):
            continue
        for idx, stmt in enumerate(body[:-1]):
            if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                next_stmt = body[idx + 1]
                unreachable.append(getattr(next_stmt, "lineno", stmt.lineno))
                break
    return unreachable


def _normalize_function_body_hash(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Вычисляет структурный SHA-256 хеш тела функции без учёта имени, строк и docstring."""
    stmts = list(func_node.body)
    if (
        stmts
        and isinstance(stmts[0], ast.Expr)
        and isinstance(stmts[0].value, ast.Constant)
        and isinstance(stmts[0].value.value, str)
    ):
        stmts = stmts[1:]
    body_dump = "".join(ast.dump(stmt, include_attributes=False) for stmt in stmts)
    return hashlib.sha256(body_dump.encode("utf-8")).hexdigest()


class StaticAnalyzerService:
    """Сервис статического анализа Python-проектов и выявления 6 видов запахов кода."""

    def analyze_source(self, source: str, file_path: str) -> tuple[dict[str, Any], list[FindingCandidate]]:
        """Анализирует один Python-файл и возвращает его метрики и список находок."""
        tree = ast.parse(source)
        lines = source.splitlines()
        file_loc = len(lines)
        comment_ratio = _compute_comment_ratio(source)

        try:
            cc_blocks = cc_visit(source)
            mi_score = round(float(mi_visit(source, multi=True)), 2)
        except (SyntaxError, ValueError, TypeError, ZeroDivisionError):
            cc_blocks = []
            mi_score = 100.0

        cc_map = {(b.name, b.lineno): int(b.complexity) for b in cc_blocks}
        findings: list[FindingCandidate] = []

        # 1. Запах dead_code: неиспользуемые импорты на уровне модуля
        for imp_name, imp_line in _find_unused_imports(tree):
            findings.append(
                FindingCandidate(
                    file_path=file_path,
                    symbol_name=imp_name,
                    start_line=imp_line,
                    end_line=imp_line,
                    smell_type="dead_code",
                    description=f"Неиспользуемый импорт '{imp_name}'.",
                    feature_vector={
                        "loc": 1.0,
                        "cyclomatic_complexity": 1.0,
                        "max_nesting_depth": 0.0,
                        "num_params": 0.0,
                        "num_returns": 0.0,
                        "num_branches": 0.0,
                        "num_local_vars": 0.0,
                        "num_calls": 0.0,
                        "has_docstring": 0.0,
                        "maintainability_index": mi_score,
                        "comment_ratio": comment_ratio,
                    },
                )
            )

        # Сопоставляем методы с классами, чтобы корректно учитывать self/cls
        method_nodes: set[int] = set()
        class_nodes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
        for cls in class_nodes:
            methods = [
                n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            for m in methods:
                method_nodes.add(id(m))

            cls_start = getattr(cls, "lineno", 1)
            cls_end = getattr(cls, "end_lineno", cls_start) or cls_start
            cls_loc = max(1, cls_end - cls_start + 1)

            # 2. Запах god_class: слишком большой класс по числу методов или строк
            if len(methods) >= GOD_CLASS_METHODS_THRESHOLD or cls_loc >= GOD_CLASS_LOC_THRESHOLD:
                findings.append(
                    FindingCandidate(
                        file_path=file_path,
                        symbol_name=cls.name,
                        start_line=cls_start,
                        end_line=cls_end,
                        smell_type="god_class",
                        description=(
                            f"Большой класс '{cls.name}': {len(methods)} методов, {cls_loc} строк."
                        ),
                        feature_vector={
                            "loc": float(cls_loc),
                            "cyclomatic_complexity": float(max(1, len(methods))),
                            "max_nesting_depth": float(_compute_max_nesting(cls, 0)),
                            "num_params": 0.0,
                            "num_returns": 0.0,
                            "num_branches": float(len(methods)),
                            "num_local_vars": float(len(cls.body)),
                            "num_calls": 0.0,
                            "has_docstring": 1.0 if ast.get_docstring(cls) else 0.0,
                            "maintainability_index": mi_score,
                            "comment_ratio": comment_ratio,
                        },
                    )
                )

        # Анализируем все функции и методы файла
        func_nodes = [
            n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        func_ccs: list[int] = []
        dup_candidates: list[tuple[str, str, int, int, dict[str, float]]] = []

        for fn in func_nodes:
            start_line = getattr(fn, "lineno", 1)
            end_line = getattr(fn, "end_lineno", start_line) or start_line
            loc = max(1, end_line - start_line + 1)
            cc_val = cc_map.get((fn.name, start_line), 1)
            func_ccs.append(cc_val)

            max_nesting = _compute_max_nesting(fn, 0)
            num_params = _count_effective_params(fn, is_method=id(fn) in method_nodes)
            num_returns, num_branches, num_local_vars, num_calls = _count_function_internals(fn)
            has_docstring = 1.0 if ast.get_docstring(fn) else 0.0

            features = {
                "loc": float(loc),
                "cyclomatic_complexity": float(cc_val),
                "max_nesting_depth": float(max_nesting),
                "num_params": float(num_params),
                "num_returns": float(num_returns),
                "num_branches": float(num_branches),
                "num_local_vars": float(num_local_vars),
                "num_calls": float(num_calls),
                "has_docstring": has_docstring,
                "maintainability_index": mi_score,
                "comment_ratio": comment_ratio,
            }

            # 3. Запах long_method
            if loc >= LONG_METHOD_LOC_THRESHOLD or cc_val >= LONG_METHOD_CC_THRESHOLD:
                findings.append(
                    FindingCandidate(
                        file_path=file_path,
                        symbol_name=fn.name,
                        start_line=start_line,
                        end_line=end_line,
                        smell_type="long_method",
                        description=(
                            f"Длинный/сложный метод '{fn.name}' (LOC={loc}, CC={cc_val})."
                        ),
                        feature_vector=features,
                    )
                )

            # 4. Запах long_parameter_list
            if num_params >= LONG_PARAM_LIST_THRESHOLD:
                findings.append(
                    FindingCandidate(
                        file_path=file_path,
                        symbol_name=fn.name,
                        start_line=start_line,
                        end_line=end_line,
                        smell_type="long_parameter_list",
                        description=(
                            f"Слишком длинный список параметров у '{fn.name}' ({num_params})."
                        ),
                        feature_vector=features,
                    )
                )

            # 5. Запах deep_nesting
            if max_nesting >= DEEP_NESTING_THRESHOLD:
                findings.append(
                    FindingCandidate(
                        file_path=file_path,
                        symbol_name=fn.name,
                        start_line=start_line,
                        end_line=end_line,
                        smell_type="deep_nesting",
                        description=(
                            f"Глубокая вложенность в '{fn.name}' (глубина={max_nesting})."
                        ),
                        feature_vector=features,
                    )
                )

            # Запах dead_code: недостижимые операторы после return/raise
            for unreach_line in _find_unreachable_lines(fn):
                findings.append(
                    FindingCandidate(
                        file_path=file_path,
                        symbol_name=fn.name,
                        start_line=unreach_line,
                        end_line=end_line,
                        smell_type="dead_code",
                        description=(
                            f"Недостижимый код в функции '{fn.name}' начиная со строки {unreach_line}."
                        ),
                        feature_vector=features,
                    )
                )

            # Кандидат для межфайлового поиска дубликатов
            if loc >= DUPLICATE_MIN_LOC:
                body_hash = _normalize_function_body_hash(fn)
                dup_candidates.append((body_hash, fn.name, start_line, end_line, features))

        file_metrics = {
            "loc": file_loc,
            "functions": len(func_nodes),
            "classes": len(class_nodes),
            "maintainability_index": mi_score,
            "func_ccs": func_ccs,
            "dup_candidates": dup_candidates,
        }
        return file_metrics, findings

    def analyze_project(self, project_dir: Path) -> ProjectAnalysisReport:
        """Выполняет статический анализ всех .py файлов в каталоге проекта."""
        py_files = [
            p
            for p in sorted(project_dir.rglob("*.py"))
            if not any(part in EXCLUDED_DIRS for part in p.parts)
        ]

        all_findings: list[FindingCandidate] = []
        warnings: list[str] = []
        total_loc = 0
        total_functions = 0
        total_classes = 0
        analyzed_files = 0
        all_ccs: list[int] = []
        all_mis: list[float] = []

        # Группируем функции по структурному хешу для выявления duplicate_code по всему проекту
        hash_index: dict[str, list[tuple[str, str, int, int, dict[str, float]]]] = defaultdict(list)

        for py_file in py_files:
            rel_path = str(py_file.relative_to(project_dir)).replace("\\", "/")
            try:
                source = py_file.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError) as exc:
                warnings.append(f"{rel_path}: не удалось прочитать файл ({exc}).")
                continue

            try:
                file_metrics, file_findings = self.analyze_source(source, file_path=rel_path)
            except SyntaxError as exc:
                warnings.append(f"{rel_path}: синтаксическая ошибка (строка {exc.lineno}).")
                continue

            analyzed_files += 1
            total_loc += file_metrics["loc"]
            total_functions += file_metrics["functions"]
            total_classes += file_metrics["classes"]
            all_ccs.extend(file_metrics["func_ccs"])
            all_mis.append(file_metrics["maintainability_index"])
            all_findings.extend(file_findings)

            for body_hash, sym, s_line, e_line, fvec in file_metrics["dup_candidates"]:
                hash_index[body_hash].append((rel_path, sym, s_line, e_line, fvec))

        # 6. Запах duplicate_code: функции с идентичной структурой AST-тела
        for occurrences in hash_index.values():
            if len(occurrences) < 2:
                continue
            ref_file, ref_sym, ref_line, _, _ = occurrences[0]
            for rel_path, sym, s_line, e_line, fvec in occurrences[1:]:
                all_findings.append(
                    FindingCandidate(
                        file_path=rel_path,
                        symbol_name=sym,
                        start_line=s_line,
                        end_line=e_line,
                        smell_type="duplicate_code",
                        description=(
                            f"Дублирование тела функции '{sym}' "
                            f"(совпадает с {ref_file}:{ref_sym} на строке {ref_line})."
                        ),
                        feature_vector=fvec,
                    )
                )

        findings_by_smell: dict[str, int] = defaultdict(int)
        for item in all_findings:
            findings_by_smell[item.smell_type] += 1

        summary = {
            "total_files": len(py_files),
            "analyzed_files": analyzed_files,
            "skipped_files": len(py_files) - analyzed_files,
            "total_functions": total_functions,
            "total_classes": total_classes,
            "total_loc": total_loc,
            "avg_cyclomatic_complexity": round(sum(all_ccs) / len(all_ccs), 2) if all_ccs else 0.0,
            "avg_maintainability_index": round(sum(all_mis) / len(all_mis), 2) if all_mis else 100.0,
            "total_findings": len(all_findings),
            "findings_by_smell": dict(findings_by_smell),
        }
        return ProjectAnalysisReport(
            metrics_summary=summary,
            findings=all_findings,
            warnings=warnings,
        )
