"""Тесты экспорта отчётов (JSON/PDF) и безопасного чтения файлов проекта (FR-11, NFR-02)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings


def _prepare_analyzed_project(
    client: TestClient, email: str
) -> tuple[dict[str, str], str, str]:
    """Создаёт пользователя, загружает проект, запускает анализ и возвращает (headers, project_id, run_id)."""
    client.post("/api/v1/auth/register", json={"email": email, "password": "StrongPassword123"})
    token = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "StrongPassword123"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("app.py", b"import unused_sys\n\ndef run_task():\n    return 10\n")

    proj = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "ReportProj"},
        files={"file": ("rep.zip", buf.getvalue(), "application/zip")},
    ).json()

    run = client.post(f"/api/v1/projects/{proj['id']}/analyze", headers=headers).json()
    return headers, proj["id"], run["id"]


def test_export_json_and_pdf_reports(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Проверяет структуру JSON-отчёта, валидность заголовка PDF и защиту от IDOR."""
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_path / "projects")
    headers, project_id, run_id = _prepare_analyzed_project(client, "rep_owner@tulsu.ru")

    # Экспорт JSON
    json_resp = client.get(f"/api/v1/runs/{run_id}/report", params={"format": "json"}, headers=headers)
    assert json_resp.status_code == 200
    data = json_resp.json()
    assert data["run_id"] == run_id
    assert data["project"]["name"] == "ReportProj"
    assert "metrics_before" in data
    assert "patch_summary" in data
    assert len(data["findings"]) >= 1

    # Экспорт PDF
    pdf_resp = client.get(f"/api/v1/runs/{run_id}/report", params={"format": "pdf"}, headers=headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"].startswith("application/pdf")
    assert pdf_resp.content.startswith(b"%PDF-1.4")
    assert pdf_resp.content.rstrip().endswith(b"%%EOF")

    # Неподдерживаемый формат отклоняется валидацией (422)
    bad_fmt = client.get(f"/api/v1/runs/{run_id}/report", params={"format": "xml"}, headers=headers)
    assert bad_fmt.status_code == 422

    # Чтение исходного файла и защита от path traversal
    file_resp = client.get(
        f"/api/v1/projects/{project_id}/files/content",
        params={"path": "app.py"},
        headers=headers,
    )
    assert file_resp.status_code == 200
    assert "def run_task" in file_resp.json()["content"]

    trav_resp = client.get(
        f"/api/v1/projects/{project_id}/files/content",
        params={"path": "../secret.txt"},
        headers=headers,
    )
    assert trav_resp.status_code == 400

    # Защита от IDOR: чужой пользователь получает 403
    client.post(
        "/api/v1/auth/register", json={"email": "rep_other@tulsu.ru", "password": "StrongPassword123"}
    )
    other_tok = client.post(
        "/api/v1/auth/login", json={"email": "rep_other@tulsu.ru", "password": "StrongPassword123"}
    ).json()["access_token"]
    other_headers = {"Authorization": f"Bearer {other_tok}"}

    assert client.get(f"/api/v1/runs/{run_id}/report", headers=other_headers).status_code == 403
    assert (
        client.get(
            f"/api/v1/projects/{project_id}/files/content",
            params={"path": "app.py"},
            headers=other_headers,
        ).status_code
        == 403
    )
