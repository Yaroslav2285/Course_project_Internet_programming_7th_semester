"""Модульные тесты движка рефакторинга LibCST для всех 4 видов преобразований (FR-06)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.services.refactoring import RefactoringEngine


def test_remove_dead_code_unused_import_and_unreachable() -> None:
    """Проверяет удаление неиспользуемого импорта и недостижимого кода с сохранением комментариев."""
    engine = RefactoringEngine()
    src = (
        "# Важный комментарий\n"
        "import os, math\n\n"
        "def area(r):\n"
        "    return math.pi * r * r\n"
    )
    prop = engine.refactor_remove_dead_code(src, "geom.py", "os")
    assert prop is not None
    assert prop.refactoring_type == "remove_dead_code"
    assert "# Важный комментарий" in prop.refactored_source
    assert "import math" in prop.refactored_source
    assert "os" not in prop.refactored_source
    assert "--- a/geom.py" in prop.unified_diff

    src_unreach = (
        "def compute(x):\n"
        "    return x + 1\n"
        "    dead_code = 42\n"
    )
    prop2 = engine.refactor_remove_dead_code(src_unreach, "calc.py", "compute")
    assert prop2 is not None
    assert "dead_code" not in prop2.refactored_source


def test_guard_clauses_reduces_nesting_and_preserves_behavior() -> None:
    """Проверяет замену вложенного if на guard clause и эквивалентность результата."""
    engine = RefactoringEngine()
    src = (
        "def check(a, b):\n"
        "    if a > 0:\n"
        "        if b > 0:\n"
        "            return a + b\n"
        "    return 0\n"
    )
    prop = engine.refactor_guard_clauses(src, "logic.py", "check")
    assert prop is not None
    assert prop.refactoring_type == "guard_clauses"
    assert "if not (" in prop.refactored_source

    # Проверяем эквивалентность поведения исходной и отрефакторенной функции
    ns_before: dict = {}
    ns_after: dict = {}
    exec(src, ns_before)
    exec(prop.refactored_source, ns_after)
    for a, b in [(-1, 5), (5, -1), (0, 0), (3, 4)]:
        assert ns_before["check"](a, b) == ns_after["check"](a, b)


def test_rename_pep8_local_variables_preserves_attributes() -> None:
    """Проверяет переименование camelCase локальных переменных в snake_case."""
    engine = RefactoringEngine()
    src = (
        "def summarize(items):\n"
        "    totalSum = 0\n"
        "    for itemCount in items:\n"
        "        totalSum += itemCount\n"
        "    return totalSum\n"
    )
    prop = engine.refactor_rename_pep8(src, "stats.py", "summarize")
    assert prop is not None
    assert prop.refactoring_type == "rename_pep8"
    assert "total_sum" in prop.refactored_source
    assert "item_count" in prop.refactored_source
    assert "totalSum" not in prop.refactored_source

    ns_before: dict = {}
    ns_after: dict = {}
    exec(src, ns_before)
    exec(prop.refactored_source, ns_after)
    assert ns_before["summarize"]([1, 2, 3, 4]) == ns_after["summarize"]([1, 2, 3, 4])


def test_extract_method_creates_helper_and_preserves_behavior() -> None:
    """Проверяет выделение блока длинной функции в вспомогательную функцию."""
    engine = RefactoringEngine()
    src = (
        "def process_order(price, qty):\n"
        "    subtotal = price * qty\n"
        "    discount = subtotal * 0.1\n"
        "    taxable = subtotal - discount\n"
        "    tax = taxable * 0.2\n"
        "    shipping = 50\n"
        "    total = taxable + tax + shipping\n"
        "    return round(total, 2)\n"
    )
    prop = engine.refactor_extract_method(src, "orders.py", "process_order")
    assert prop is not None
    assert prop.refactoring_type == "extract_method"
    assert "def _extracted_process_order(" in prop.refactored_source

    ns_before: dict = {}
    ns_after: dict = {}
    exec(src, ns_before)
    exec(prop.refactored_source, ns_after)
    assert ns_before["process_order"](100, 3) == ns_after["process_order"](100, 3)


def test_analyze_generates_patches_and_reject_endpoint(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Проверяет генерацию патчей при анализе и отклонение патча через API."""
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "projects")

    client.post(
        "/api/v1/auth/register",
        json={"email": "ref@tulsu.ru", "password": "StrongPassword123"},
    )
    token = client.post(
        "/api/v1/auth/login",
        json={"email": "ref@tulsu.ru", "password": "StrongPassword123"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mod.py", b"import unused_lib\n\ndef ok():\n    return 1\n")

    proj = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "RefDemo"},
        files={"file": ("demo.zip", buf.getvalue(), "application/zip")},
    ).json()

    run = client.post(f"/api/v1/projects/{proj['id']}/analyze", headers=headers).json()
    findings = client.get(f"/api/v1/runs/{run['id']}/findings", headers=headers).json()
    patches = [f["patch"] for f in findings if f["patch"] is not None]
    assert len(patches) >= 1
    assert patches[0]["status"] == "pending"
    assert "-import unused_lib" in patches[0]["unified_diff"]

    rejected = client.post(f"/api/v1/patches/{patches[0]['id']}/reject", headers=headers)
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
