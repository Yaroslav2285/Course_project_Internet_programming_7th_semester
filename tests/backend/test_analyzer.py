"""Модульные тесты статического анализатора на эталонных фрагментах (FR-03, FR-04)."""

from __future__ import annotations

from pathlib import Path

from backend.app.services.analyzer import StaticAnalyzerService


def test_clean_code_produces_no_findings(tmp_path: Path) -> None:
    """Чистый компактный модуль не должен вызывать ложных срабатываний."""
    (tmp_path / "clean.py").write_text(
        '"""Чистый модуль."""\n\n'
        "def add(a: int, b: int) -> int:\n"
        '    """Складывает два числа."""\n'
        "    return a + b\n",
        encoding="utf-8",
    )
    report = StaticAnalyzerService().analyze_project(tmp_path)
    assert report.metrics_summary["analyzed_files"] == 1
    assert report.findings == []
    assert report.warnings == []


def test_detects_all_six_code_smells(tmp_path: Path) -> None:
    """Проверяет обнаружение всех 6 запахов кода на эталонном наборе файлов."""
    # 1) Неиспользуемый импорт, недостижимый код, длинный список параметров и вложенность
    body_lines = "\n".join(f"    total += {i}" for i in range(42))
    sample_a = (
        "import os\n"
        "import json\n\n"
        "def too_many_params(a, b, c, d, e, f):\n"
        "    return json.dumps([a, b, c, d, e, f])\n\n"
        "def deeply_nested(x):\n"
        "    if x > 0:\n"
        "        if x > 1:\n"
        "            if x > 2:\n"
        "                if x > 3:\n"
        "                    return x\n"
        "    return 0\n\n"
        "def very_long_function(n):\n"
        "    total = n\n"
        f"{body_lines}\n"
        "    return total\n"
        "    dead_var = 999\n\n"
        "def calc_first(items):\n"
        "    acc = 0\n"
        "    for item in items:\n"
        "        if item > 0:\n"
        "            acc += item * 2\n"
        "    return acc\n"
    )

    # 2) God class (11 методов) + структурный дубликат calc_first (duplicate_code)
    methods = "\n".join(f"    def m_{i}(self):\n        return {i}\n" for i in range(11))
    sample_b = (
        "class MegaService:\n"
        f"{methods}\n"
        "def calc_second(items):\n"
        "    acc = 0\n"
        "    for item in items:\n"
        "        if item > 0:\n"
        "            acc += item * 2\n"
        "    return acc\n"
    )

    (tmp_path / "mod_a.py").write_text(sample_a, encoding="utf-8")
    (tmp_path / "mod_b.py").write_text(sample_b, encoding="utf-8")

    report = StaticAnalyzerService().analyze_project(tmp_path)
    found_smells = {item.smell_type for item in report.findings}

    expected = {
        "long_method",
        "god_class",
        "long_parameter_list",
        "deep_nesting",
        "dead_code",
        "duplicate_code",
    }
    assert expected.issubset(found_smells)
    assert report.metrics_summary["analyzed_files"] == 2
    assert report.metrics_summary["total_findings"] >= 6

    # Проверяем, что вектор признаков содержит все 11 обязательных ключей для ML
    for item in report.findings:
        assert len(item.feature_vector) == 11


def test_syntax_error_file_is_skipped_with_warning(tmp_path: Path) -> None:
    """Файл с синтаксической ошибкой пропускается с предупреждением без падения анализа."""
    (tmp_path / "broken.py").write_text("def broken(:\n    pass\n", encoding="utf-8")
    (tmp_path / "ok.py").write_text("def ok():\n    return 1\n", encoding="utf-8")

    report = StaticAnalyzerService().analyze_project(tmp_path)
    assert report.metrics_summary["total_files"] == 2
    assert report.metrics_summary["analyzed_files"] == 1
    assert report.metrics_summary["skipped_files"] == 1
    assert len(report.warnings) == 1
    assert "broken.py" in report.warnings[0]
