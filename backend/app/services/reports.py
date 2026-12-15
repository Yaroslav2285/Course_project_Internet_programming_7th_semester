"""Сервис формирования аналитических отчётов в форматах JSON и PDF (FR-11).

Формирует структурированный JSON-отчёт и компактный валидный PDF 1.4
без внешних бинарных зависимостей (для гарантированной переносимости).
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from backend.app.db.models import AnalysisRun

# Таблица транслитерации кириллицы для базового PDF-шрифта Type1 (Helvetica)
_CYR_TO_LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def _to_pdf_ascii(text: str) -> str:
    """Преобразует строку в безопасный ASCII для PDF-оператора Tj."""
    out: list[str] = []
    for ch in text:
        low = ch.lower()
        if low in _CYR_TO_LAT:
            mapped = _CYR_TO_LAT[low]
            out.append(mapped.upper() if ch.isupper() else mapped)
        elif 32 <= ord(ch) <= 126:
            out.append(ch)
        else:
            out.append(" ")
    cleaned = "".join(out)
    return cleaned.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_json_report(run: AnalysisRun) -> dict[str, Any]:
    """Собирает полный аналитический отчёт по запуску в виде словаря JSON."""
    patch_statuses: Counter[str] = Counter()
    findings_data: list[dict[str, Any]] = []

    for f in sorted(run.findings, key=lambda item: item.ml_score, reverse=True):
        patch_info = None
        if f.patch is not None:
            patch_statuses[f.patch.status] += 1
            patch_info = {
                "id": f.patch.id,
                "refactoring_type": f.patch.refactoring_type,
                "status": f.patch.status,
            }
        findings_data.append(
            {
                "id": f.id,
                "file_path": f.file_path,
                "symbol_name": f.symbol_name,
                "start_line": f.start_line,
                "end_line": f.end_line,
                "smell_type": f.smell_type,
                "ml_score": f.ml_score,
                "priority": f.priority,
                "patch": patch_info,
            }
        )

    return {
        "run_id": run.id,
        "project": {
            "id": run.project.id,
            "name": run.project.name,
            "source_type": run.project.source_type,
        },
        "status": run.status,
        "model_version": run.model_version,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "metrics_before": run.metrics_before or {},
        "metrics_after": run.metrics_after,
        "patch_summary": {
            "applied": patch_statuses.get("applied", 0),
            "rejected": patch_statuses.get("rejected", 0),
            "rolled_back": patch_statuses.get("rolled_back", 0),
            "pending": patch_statuses.get("pending", 0),
        },
        "findings": findings_data,
    }


def _render_simple_pdf(lines: list[str]) -> bytes:
    """Генерирует минимальный валидный одностраничный/многострочный PDF 1.4."""
    # Ограничиваем число строк на странице для аккуратной вёрстки А4
    visible_lines = lines[:48]
    stream_cmds = ["BT", "/F1 10 Tf", "50 790 Td", "14 TL"]
    for idx, raw_line in enumerate(visible_lines):
        escaped = _to_pdf_ascii(raw_line[:95])
        if idx == 0:
            stream_cmds.append(f"({escaped}) Tj")
        else:
            stream_cmds.append(f"T* ({escaped}) Tj")
    stream_cmds.append("ET")
    stream_bytes = "\n".join(stream_cmds).encode("ascii")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        ),
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    pdf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(pdf)


def build_pdf_report(run: AnalysisRun) -> bytes:
    """Формирует PDF-отчёт о результатах анализа и рефакторинга."""
    data = build_json_report(run)
    mb = data["metrics_before"]
    ma = data["metrics_after"] or {}
    ps = data["patch_summary"]

    lines = [
        "LEGACY CODE REFACTORING SYSTEM - ANALYSIS REPORT",
        f"Project: {data['project']['name']} ({data['project']['source_type']})",
        f"Run ID: {data['run_id']}",
        f"ML Model Version: {data['model_version']}",
        "-" * 75,
        "METRICS BEFORE REFACTORING:",
        f"  Analyzed files: {mb.get('analyzed_files', 0)} | Total LOC: {mb.get('total_loc', 0)}",
        (
            f"  Avg Cyclomatic Complexity: {mb.get('avg_cyclomatic_complexity', 0)} | "
            f"Avg MI: {mb.get('avg_maintainability_index', 0)}"
        ),
        f"  Total findings: {mb.get('total_findings', 0)}",
    ]

    if ma:
        lines.extend(
            [
                "METRICS AFTER REFACTORING:",
                f"  Total LOC: {ma.get('total_loc', 0)} | Total findings: {ma.get('total_findings', 0)}",
                (
                    f"  Avg Cyclomatic Complexity: {ma.get('avg_cyclomatic_complexity', 0)} | "
                    f"Avg MI: {ma.get('avg_maintainability_index', 0)}"
                ),
            ]
        )

    lines.extend(
        [
            "-" * 75,
            (
                f"PATCH SUMMARY: applied={ps['applied']}, rejected={ps['rejected']}, "
                f"rolled_back={ps['rolled_back']}, pending={ps['pending']}"
            ),
            "-" * 75,
            "TOP FINDINGS (sorted by ML priority score):",
        ]
    )

    for idx, f in enumerate(data["findings"][:25], start=1):
        p_status = f["patch"]["status"] if f["patch"] else "no_patch"
        lines.append(
            f"{idx}. [{f['priority'].upper()} {f['ml_score']:.2f}] "
            f"{f['smell_type']} @ {f['file_path']}:{f['start_line']} "
            f"({f['symbol_name']}) -> {p_status}"
        )

    return _render_simple_pdf(lines)
