"""Движок автоматического рефакторинга Python-кода на основе LibCST.

Реализует 4 синтаксически точных преобразования с сохранением комментариев
и форматирования исходного кода (требование FR-06):
1) remove_dead_code — удаление неиспользуемых импортов и недостижимого кода;
2) guard_clauses — замена вложенных условий граничными операторами;
3) rename_pep8 — приведение локальных идентификаторов к стилю snake_case (PEP 8);
4) extract_method — выделение безопасного фрагмента длинной функции в вспомогательную.
"""

from __future__ import annotations

import ast
import difflib
import re
from dataclasses import dataclass

import libcst as cst

_CAMEL_RE_1 = re.compile(r"(.)([A-Z][a-z]+)")
_CAMEL_RE_2 = re.compile(r"([a-z0-9])([A-Z])")


@dataclass
class PatchProposal:
    """Сформированное предложение по рефакторингу файла."""

    refactoring_type: str
    original_source: str
    refactored_source: str
    unified_diff: str


def to_snake_case(name: str) -> str:
    """Преобразует идентификатор из camelCase в snake_case по PEP 8."""
    step1 = _CAMEL_RE_1.sub(r"\1_\2", name)
    return _CAMEL_RE_2.sub(r"\1_\2", step1).lower()


def build_unified_diff(original: str, refactored: str, file_path: str) -> str:
    """Формирует стандартный патч в формате unified diff."""
    diff_lines = difflib.unified_diff(
        original.splitlines(keepends=True),
        refactored.splitlines(keepends=True),
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}",
    )
    return "".join(diff_lines)


def _is_valid_python(source: str) -> bool:
    """Проверяет, что результат преобразования синтаксически корректен."""
    try:
        ast.parse(source)
        return True
    except SyntaxError:
        return False


class _UnusedImportRemover(cst.CSTTransformer):
    """Удаляет указанный неиспользуемый импорт, сохраняя остальные имена в строке."""

    def __init__(self, target_name: str) -> None:
        self.target_name = target_name

    def _alias_bound_name(self, alias: cst.ImportAlias) -> str:
        if alias.asname is not None and isinstance(alias.asname.name, cst.Name):
            return alias.asname.name.value
        if isinstance(alias.name, cst.Name):
            return alias.name.value
        if isinstance(alias.name, cst.Attribute):
            # Для import a.b.c связанное имя в области видимости — 'a'
            curr: cst.BaseExpression = alias.name
            while isinstance(curr, cst.Attribute):
                curr = curr.value
            if isinstance(curr, cst.Name):
                return curr.value
        return ""

    def leave_Import(
        self, original_node: cst.Import, updated_node: cst.Import
    ) -> cst.Import | cst.RemovalSentinel:
        remaining = [a for a in updated_node.names if self._alias_bound_name(a) != self.target_name]
        if not remaining:
            return cst.RemoveFromParent()
        if len(remaining) != len(updated_node.names):
            # Убираем лишнюю запятую у последнего оставшегося элемента
            remaining[-1] = remaining[-1].with_changes(comma=cst.MaybeSentinel.DEFAULT)
            return updated_node.with_changes(names=remaining)
        return updated_node

    def leave_ImportFrom(
        self, original_node: cst.ImportFrom, updated_node: cst.ImportFrom
    ) -> cst.ImportFrom | cst.RemovalSentinel:
        if isinstance(updated_node.names, cst.ImportStar):
            return updated_node
        remaining = [a for a in updated_node.names if self._alias_bound_name(a) != self.target_name]
        if not remaining:
            return cst.RemoveFromParent()
        if len(remaining) != len(updated_node.names):
            remaining[-1] = remaining[-1].with_changes(comma=cst.MaybeSentinel.DEFAULT)
            return updated_node.with_changes(names=remaining)
        return updated_node


class _UnreachableCodeRemover(cst.CSTTransformer):
    """Удаляет недостижимые операторы после return/raise/break/continue внутри функции."""

    def __init__(self, func_name: str) -> None:
        self.func_name = func_name
        self._in_target = False

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool | None:
        if node.name.value == self.func_name:
            self._in_target = True
        return True

    def leave_FunctionDef(
        self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef
    ) -> cst.FunctionDef:
        if original_node.name.value == self.func_name:
            self._in_target = False
        return updated_node

    def leave_IndentedBlock(
        self, original_node: cst.IndentedBlock, updated_node: cst.IndentedBlock
    ) -> cst.IndentedBlock:
        if not self._in_target:
            return updated_node

        new_body: list[cst.BaseStatement] = []
        for stmt in updated_node.body:
            new_body.append(stmt)
            if isinstance(stmt, cst.SimpleStatementLine) and any(
                isinstance(small, (cst.Return, cst.Raise, cst.Break, cst.Continue))
                for small in stmt.body
            ):
                # Все последующие операторы в этом блоке недостижимы
                break

        if len(new_body) != len(updated_node.body):
            return updated_node.with_changes(body=new_body)
        return updated_node


class _GuardClauseTransformer(cst.CSTTransformer):
    """Заменяет вложенный if без else перед return на граничный оператор (guard clause)."""

    def __init__(self, func_name: str) -> None:
        self.func_name = func_name

    def leave_FunctionDef(
        self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef
    ) -> cst.FunctionDef:
        if updated_node.name.value != self.func_name:
            return updated_node
        if not isinstance(updated_node.body, cst.IndentedBlock):
            return updated_node

        stmts = list(updated_node.body.body)
        # Ищем паттерн: [..., if cond: <IndentedBlock>, return <fallback>]
        if len(stmts) >= 2 and isinstance(stmts[-2], cst.If) and stmts[-2].orelse is None:
            if_node = stmts[-2]
            fallback_stmt = stmts[-1]
            is_return_fallback = isinstance(fallback_stmt, cst.SimpleStatementLine) and any(
                isinstance(s, cst.Return) for s in fallback_stmt.body
            )
            if is_return_fallback and isinstance(if_node.body, cst.IndentedBlock):
                negated_test = cst.UnaryOperation(
                    operator=cst.Not(),
                    expression=if_node.test.with_changes(
                        lpar=[cst.LeftParen()],
                        rpar=[cst.RightParen()],
                    ),
                )
                guard_if = cst.If(
                    test=negated_test,
                    body=cst.IndentedBlock(body=[fallback_stmt]),
                )
                lifted_body = list(if_node.body.body)
                # Сохраняем fallback_stmt в конце, если поднятый блок не заканчивается return/raise
                ends_with_terminator = bool(lifted_body) and isinstance(
                    lifted_body[-1], cst.SimpleStatementLine
                ) and any(
                    isinstance(s, (cst.Return, cst.Raise)) for s in lifted_body[-1].body
                )
                tail = [] if ends_with_terminator else [fallback_stmt]
                new_body = stmts[:-2] + [guard_if] + lifted_body + tail
                return updated_node.with_changes(
                    body=updated_node.body.with_changes(body=new_body)
                )
        return updated_node


class _Pep8LocalRenamer(cst.CSTTransformer):
    """Переименовывает локальные camelCase-переменные внутри целевой функции в snake_case."""

    def __init__(self, func_name: str, rename_map: dict[str, str]) -> None:
        self.func_name = func_name
        self.rename_map = rename_map
        self._depth = 0

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool | None:
        if node.name.value == self.func_name:
            self._depth += 1
        return True

    def leave_FunctionDef(
        self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef
    ) -> cst.FunctionDef:
        if original_node.name.value == self.func_name:
            self._depth -= 1
        return updated_node

    def leave_Attribute(
        self, original_node: cst.Attribute, updated_node: cst.Attribute
    ) -> cst.Attribute:
        # Не переименовываем имя атрибута obj.camelAttr, меняем только obj
        if updated_node.attr.value != original_node.attr.value:
            return updated_node.with_changes(attr=original_node.attr)
        return updated_node

    def leave_Name(self, original_node: cst.Name, updated_node: cst.Name) -> cst.Name:
        if self._depth > 0 and updated_node.value in self.rename_map:
            return updated_node.with_changes(value=self.rename_map[updated_node.value])
        return updated_node


def _collect_camel_case_locals(source: str, func_name: str) -> dict[str, str]:
    """Находит локальные переменные в camelCase внутри функции (без параметров)."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
            params = {
                a.arg
                for a in (
                    list(node.args.posonlyargs)
                    + list(node.args.args)
                    + list(node.args.kwonlyargs)
                )
            }
            if node.args.vararg:
                params.add(node.args.vararg.arg)
            if node.args.kwarg:
                params.add(node.args.kwarg.arg)

            local_stores = {
                n.id
                for n in ast.walk(node)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
            }
            rename_map: dict[str, str] = {}
            for var in sorted(local_stores - params):
                # Ищем именно camelCase (начинается со строчной, содержит заглавную)
                if var and var[0].islower() and any(ch.isupper() for ch in var):
                    snake = to_snake_case(var)
                    if snake != var and snake not in local_stores and snake not in params:
                        rename_map[var] = snake
            return rename_map
    return {}


def _extract_method_source(source: str, func_name: str) -> str | None:
    """Выделяет первую половину безопасного блока длинной функции в вспомогательную."""
    # Не выделяем повторно уже сгенерированные вспомогательные функции
    if func_name.startswith("_extracted_"):
        return None

    tree = ast.parse(source)
    target_fn: ast.FunctionDef | None = None
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            target_fn = node
            break

    if target_fn is None or len(target_fn.body) < 6:
        return None

    # Выделяем первую половину тела функции, чтобы обе функции стали короче
    start_idx = 1
    end_idx = max(start_idx + 2, len(target_fn.body) // 2 + 1)
    end_idx = min(end_idx, len(target_fn.body) - 1)
    chunk = target_fn.body[start_idx:end_idx]

    # Не выделяем блок, если внутри есть return/yield/break/continue
    for stmt in chunk:
        for sub in ast.walk(stmt):
            if isinstance(sub, (ast.Return, ast.Yield, ast.YieldFrom, ast.Break, ast.Continue)):
                return None

    # Анализируем переменные до, внутри и после выделяемого блока
    def _names_in(stmts: list[ast.stmt], ctx_type: type) -> set[str]:
        return {
            n.id
            for s in stmts
            for n in ast.walk(s)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ctx_type)
        }

    param_names = {a.arg for a in target_fn.args.args}
    defined_before = param_names | _names_in(target_fn.body[:start_idx], ast.Store)
    loaded_in_chunk = _names_in(chunk, ast.Load)
    stored_in_chunk = _names_in(chunk, ast.Store)
    loaded_after = _names_in(target_fn.body[end_idx:], ast.Load)

    in_params = sorted(defined_before & (loaded_in_chunk | stored_in_chunk))
    out_vars = sorted(stored_in_chunk & loaded_after)
    if not out_vars:
        return None

    # Подбираем уникальное имя вспомогательной функции, чтобы избежать коллизии и рекурсии
    existing_names = {
        n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    base_helper = f"_extracted_{func_name}"
    helper_name = base_helper
    suffix = 2
    while helper_name in existing_names:
        helper_name = f"{base_helper}_{suffix}"
        suffix += 1

    # Используем LibCST для точной перестройки модуля с сохранением комментариев
    module = cst.parse_module(source)
    new_top_body: list[cst.BaseStatement] = []
    transformed = False

    for top_stmt in module.body:
        if (
            isinstance(top_stmt, cst.FunctionDef)
            and top_stmt.name.value == func_name
            and isinstance(top_stmt.body, cst.IndentedBlock)
            and len(top_stmt.body.body) == len(target_fn.body)
        ):
            orig_stmts = list(top_stmt.body.body)
            chunk_cst = orig_stmts[start_idx:end_idx]

            # Формируем вспомогательную функцию _extracted_<func_name>(...)
            ret_expr = ", ".join(out_vars)
            helper_params = ", ".join(in_params)
            helper_header = f"def {helper_name}({helper_params}):\n    pass\n"
            helper_fn = cst.parse_statement(helper_header)
            assert isinstance(helper_fn, cst.FunctionDef)
            ret_stmt = cst.parse_statement(f"return {ret_expr}\n")
            helper_fn = helper_fn.with_changes(
                body=cst.IndentedBlock(body=chunk_cst + [ret_stmt])
            )

            # Вызов вспомогательной функции внутри исходной
            call_stmt = cst.parse_statement(f"{ret_expr} = {helper_name}({helper_params})\n")
            updated_fn = top_stmt.with_changes(
                body=top_stmt.body.with_changes(
                    body=orig_stmts[:start_idx] + [call_stmt] + orig_stmts[end_idx:]
                )
            )
            new_top_body.append(helper_fn)
            new_top_body.append(updated_fn)
            transformed = True
        else:
            new_top_body.append(top_stmt)

    if not transformed:
        return None
    return module.with_changes(body=new_top_body).code


class RefactoringEngine:
    """Единая точка генерации предложений по рефакторингу и unified diff."""

    def refactor_remove_dead_code(
        self, source: str, file_path: str, symbol_name: str
    ) -> PatchProposal | None:
        """Удаляет неиспользуемый импорт или недостижимый код в функции."""
        module = cst.parse_module(source)
        updated = module.visit(_UnusedImportRemover(symbol_name))
        if updated.code == source:
            updated = module.visit(_UnreachableCodeRemover(symbol_name))
        return self._finalize("remove_dead_code", source, updated.code, file_path)

    def refactor_guard_clauses(self, source: str, file_path: str, func_name: str) -> PatchProposal | None:
        """Уменьшает вложенность условий с помощью граничного оператора (Guard Clause)."""
        module = cst.parse_module(source)
        updated = module.visit(_GuardClauseTransformer(func_name))
        return self._finalize("guard_clauses", source, updated.code, file_path)

    def refactor_rename_pep8(self, source: str, file_path: str, func_name: str) -> PatchProposal | None:
        """Переименовывает локальные camelCase-переменные функции в snake_case."""
        rename_map = _collect_camel_case_locals(source, func_name)
        if not rename_map:
            return None
        module = cst.parse_module(source)
        updated = module.visit(_Pep8LocalRenamer(func_name, rename_map))
        return self._finalize("rename_pep8", source, updated.code, file_path)

    def refactor_extract_method(self, source: str, file_path: str, func_name: str) -> PatchProposal | None:
        """Выделяет безопасный блок длинной функции в вспомогательную функцию."""
        refactored = _extract_method_source(source, func_name)
        if refactored is None:
            return None
        return self._finalize("extract_method", source, refactored, file_path)

    def propose_patch(
        self,
        source: str,
        file_path: str,
        smell_type: str,
        symbol_name: str,
    ) -> PatchProposal | None:
        """Подбирает и генерирует подходящий патч рефакторинга по типу запаха кода."""
        try:
            if smell_type == "dead_code":
                return self.refactor_remove_dead_code(source, file_path, symbol_name)
            if smell_type == "deep_nesting":
                return self.refactor_guard_clauses(source, file_path, symbol_name)
            if smell_type == "long_method":
                proposal = self.refactor_extract_method(source, file_path, symbol_name)
                if proposal is not None:
                    return proposal
                return self.refactor_rename_pep8(source, file_path, symbol_name)
            # Для остальных запахов проверяем возможность приведения локальных имён к PEP 8
            return self.refactor_rename_pep8(source, file_path, symbol_name)
        except (cst.ParserSyntaxError, SyntaxError, ValueError):
            return None

    def _finalize(
        self,
        refactoring_type: str,
        original: str,
        refactored: str,
        file_path: str,
    ) -> PatchProposal | None:
        """Проверяет отличие кода, валидность синтаксиса и формирует unified diff."""
        if refactored == original or not _is_valid_python(refactored):
            return None
        diff_text = build_unified_diff(original, refactored, file_path)
        if not diff_text:
            return None
        return PatchProposal(
            refactoring_type=refactoring_type,
            original_source=original,
            refactored_source=refactored,
            unified_diff=diff_text,
        )
