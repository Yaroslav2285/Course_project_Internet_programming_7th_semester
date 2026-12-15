"""Сервис применения unified diff патчей с верификацией и автоматическим откатом."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from backend.app.services.sandbox import SandboxVerifier, VerificationResult

_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def apply_unified_diff(original: str, unified_diff: str) -> str:
    """Применяет патч в формате unified diff к исходному тексту файла."""
    orig_lines = original.splitlines(keepends=True)
    diff_lines = unified_diff.splitlines(keepends=True)

    result: list[str] = []
    orig_idx = 0
    i = 0

    while i < len(diff_lines):
        line = diff_lines[i]
        if line.startswith(("---", "+++")):
            i += 1
            continue

        match = _HUNK_HEADER_RE.match(line)
        if not match:
            i += 1
            continue

        hunk_start = max(0, int(match.group(1)) - 1)
        # Копируем неизменённые строки до начала текущего фрагмента (hunk)
        result.extend(orig_lines[orig_idx:hunk_start])
        orig_idx = hunk_start
        i += 1

        while i < len(diff_lines) and not diff_lines[i].startswith(("@@ ", "--- ", "+++ ")):
            hline = diff_lines[i]
            if hline.startswith(" "):
                if orig_idx >= len(orig_lines) or orig_lines[orig_idx] != hline[1:]:
                    raise ValueError("Контекст unified diff не совпадает с текущим файлом.")
                result.append(orig_lines[orig_idx])
                orig_idx += 1
            elif hline.startswith("-"):
                if orig_idx >= len(orig_lines) or orig_lines[orig_idx] != hline[1:]:
                    raise ValueError("Удаляемая строка unified diff не совпадает с файлом.")
                orig_idx += 1
            elif hline.startswith("+"):
                result.append(hline[1:])
            elif hline.startswith("\\"):
                # Служебная строка "\ No newline at end of file"
                pass
            i += 1

    result.extend(orig_lines[orig_idx:])
    return "".join(result)


def apply_patch_with_verification(
    project_dir: Path,
    rel_file_path: str,
    unified_diff: str,
    verifier: SandboxVerifier | None = None,
) -> tuple[bool, VerificationResult]:
    """Применяет патч, проверяет синтаксис и тесты в песочнице; откатывает при сбое.

    Возвращает кортеж (applied_ok, VerificationResult).
    """
    target_file = (project_dir / rel_file_path).resolve()
    if not target_file.is_relative_to(project_dir.resolve()) or not target_file.exists():
        return False, VerificationResult(
            sandbox_status="failed",
            exit_code=-1,
            duration_ms=0,
            output_log="Целевой файл проекта не найден или выходит за пределы каталога.",
        )

    backup_text = target_file.read_text(encoding="utf-8")

    try:
        patched_text = apply_unified_diff(backup_text, unified_diff)
        ast.parse(patched_text)
    except (ValueError, SyntaxError) as exc:
        return False, VerificationResult(
            sandbox_status="syntax_error",
            exit_code=-1,
            duration_ms=0,
            output_log=f"Ошибка применения или синтаксической проверки патча: {exc}",
        )

    # Записываем патч и запускаем изолированную верификацию
    target_file.write_text(patched_text, encoding="utf-8")
    sandbox = verifier or SandboxVerifier()
    verification = sandbox.run_tests(project_dir)

    if verification.sandbox_status in {"passed", "no_tests"}:
        return True, verification

    # Автоматический откат файла из резервной копии при любой ошибке верификации
    target_file.write_text(backup_text, encoding="utf-8")
    return False, verification
