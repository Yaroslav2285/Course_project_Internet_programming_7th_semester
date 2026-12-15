"""Тесты интеграции ML-инференса и эндпоинтов анализа проекта (FR-03, FR-04, FR-05)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from ml.inference import SmellPrioritizer


def _auth_headers(client: TestClient, email: str) -> dict[str, str]:
    """Регистрирует пользователя и возвращает заголовок Authorization."""
    client.post("/api/v1/auth/register", json={"email": email, "password": "StrongPassword123"})
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "StrongPassword123"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    """Упаковывает словарь файлов в ZIP-архив в памяти."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Изолирует каталог хранения проектов для каждого теста."""
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "projects")


def test_ml_prioritizer_fallback_interface(tmp_path: Path) -> None:
    """Проверяет интерфейс SmellPrioritizer в режиме fallback (без файла .joblib)."""
    prioritizer = SmellPrioritizer(
        model_path=tmp_path / "missing.joblib",
        metadata_path=tmp_path / "missing.json",
    )
    assert prioritizer.is_fallback is True

    result = prioritizer.predict_one(
        {
            "loc": 80.0,
            "cyclomatic_complexity": 15.0,
            "max_nesting_depth": 5.0,
            "num_params": 7.0,
            "num_returns": 3.0,
            "num_branches": 12.0,
            "num_local_vars": 10.0,
            "num_calls": 8.0,
            "has_docstring": 0.0,
            "maintainability_index": 40.0,
            "comment_ratio": 0.0,
        }
    )
    assert 0.0 <= result.ml_score <= 1.0
    assert result.priority in {"high", "medium", "low"}
    assert result.priority == "high"


def test_analyze_project_and_filter_findings(client: TestClient) -> None:
    """Проверяет полный цикл: загрузка -> анализ + ML -> фильтрация находок и IDOR."""
    headers_a = _auth_headers(client, "analyst_a@tulsu.ru")
    headers_b = _auth_headers(client, "analyst_b@tulsu.ru")

    sample_code = (
        b"import unused_mod\n\n"
        b"def nested_and_many_params(a, b, c, d, e, f):\n"
        b"    if a:\n"
        b"        if b:\n"
        b"            if c:\n"
        b"                if d:\n"
        b"                    return e + f\n"
        b"    return 0\n"
    )

    upload = client.post(
        "/api/v1/projects/upload",
        headers=headers_a,
        data={"name": "Sample ML"},
        files={"file": ("sample.zip", _zip_bytes({"legacy.py": sample_code}), "application/zip")},
    )
    assert upload.status_code == 201
    project_id = upload.json()["id"]

    # Запуск анализа
    run_resp = client.post(f"/api/v1/projects/{project_id}/analyze", headers=headers_a)
    assert run_resp.status_code == 200
    run_data = run_resp.json()
    assert run_data["status"] == "completed"
    assert run_data["metrics_before"]["analyzed_files"] == 1
    assert run_data["model_version"]
    run_id = run_data["id"]

    # Получение всех находок (отсортированы по убыванию ml_score)
    findings_resp = client.get(f"/api/v1/runs/{run_id}/findings", headers=headers_a)
    assert findings_resp.status_code == 200
    findings = findings_resp.json()
    assert len(findings) >= 3
    scores = [f["ml_score"] for f in findings]
    assert scores == sorted(scores, reverse=True)

    # Фильтрация по типу запаха
    dead_resp = client.get(
        f"/api/v1/runs/{run_id}/findings",
        params={"smell_type": "dead_code"},
        headers=headers_a,
    )
    assert dead_resp.status_code == 200
    assert all(item["smell_type"] == "dead_code" for item in dead_resp.json())

    # История запусков проекта
    runs_resp = client.get(f"/api/v1/projects/{project_id}/runs", headers=headers_a)
    assert runs_resp.status_code == 200
    assert len(runs_resp.json()) == 1

    # Защита от IDOR: чужой пользователь получает 403
    assert client.post(f"/api/v1/projects/{project_id}/analyze", headers=headers_b).status_code == 403
    assert client.get(f"/api/v1/runs/{run_id}/findings", headers=headers_b).status_code == 403
