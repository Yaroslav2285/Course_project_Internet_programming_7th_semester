"""Позитивные и негативные тесты загрузки проектов и защиты от атак (FR-02, NFR-02)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings


def _register_and_get_headers(client: TestClient, email: str) -> dict[str, str]:
    """Вспомогательная функция: регистрирует пользователя и возвращает Bearer-заголовок."""
    client.post("/api/v1/auth/register", json={"email": email, "password": "StrongPassword123"})
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "StrongPassword123"})
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _make_zip_bytes(files: dict[str, bytes]) -> bytes:
    """Создаёт ZIP-архив в памяти из словаря {имя_файла: содержимое}."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Перенаправляет каталог хранения проектов во временную папку теста."""
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "projects")


def test_upload_valid_zip_and_list(client: TestClient) -> None:
    """Успешная загрузка валидного ZIP-архива с Python-кодом и его отображение в списке."""
    headers = _register_and_get_headers(client, "owner@tulsu.ru")
    archive = _make_zip_bytes({"app/main.py": b"def hello():\n    return 42\n"})

    resp = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "Legacy Demo"},
        files={"file": ("legacy.zip", archive, "application/zip")},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "Legacy Demo"
    assert data["source_type"] == "zip"

    listing = client.get("/api/v1/projects", headers=headers)
    assert listing.status_code == 200
    assert len(listing.json()) == 1


def test_upload_rejects_corrupted_zip(client: TestClient) -> None:
    """Повреждённый ZIP-файл отклоняется с кодом 400."""
    headers = _register_and_get_headers(client, "badzip@tulsu.ru")
    resp = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "Broken"},
        files={"file": ("broken.zip", b"not-a-real-zip", "application/zip")},
    )
    assert resp.status_code == 400


def test_upload_rejects_non_zip_extension(client: TestClient) -> None:
    """Файл с расширением отличным от .zip отклоняется с кодом 400."""
    headers = _register_and_get_headers(client, "ext@tulsu.ru")
    resp = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "Script"},
        files={"file": ("script.py", b"print(1)", "text/plain")},
    )
    assert resp.status_code == 400


def test_upload_rejects_path_traversal(client: TestClient) -> None:
    """Архив с путём '../evil.py' блокируется защитой от path traversal (400)."""
    headers = _register_and_get_headers(client, "trav@tulsu.ru")
    archive = _make_zip_bytes({"../evil.py": b"print('pwned')"})

    resp = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "Traversal"},
        files={"file": ("evil.zip", archive, "application/zip")},
    )
    assert resp.status_code == 400
    assert "path traversal" in resp.json()["detail"].lower()


def test_upload_rejects_zip_without_python_files(client: TestClient) -> None:
    """Архив без единого .py файла отклоняется с кодом 400."""
    headers = _register_and_get_headers(client, "nopy@tulsu.ru")
    archive = _make_zip_bytes({"README.txt": b"only text"})

    resp = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "NoPy"},
        files={"file": ("nopy.zip", archive, "application/zip")},
    )
    assert resp.status_code == 400


def test_upload_rejects_oversized_archive(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Архив, превышающий лимит max_upload_size_mb, отклоняется с кодом 413."""
    settings = get_settings()
    monkeypatch.setattr(settings, "max_upload_size_mb", 0)
    headers = _register_and_get_headers(client, "big@tulsu.ru")
    archive = _make_zip_bytes({"a.py": b"x = 1\n"})

    resp = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "TooBig"},
        files={"file": ("big.zip", archive, "application/zip")},
    )
    assert resp.status_code == 413


def test_git_import_rejects_unsafe_urls(client: TestClient) -> None:
    """Запрещены небезопасные схемы (file://) и локальные адреса (SSRF)."""
    headers = _register_and_get_headers(client, "git@tulsu.ru")
    for bad_url in ("file:///etc/passwd", "http://github.com/user/repo", "https://127.0.0.1/repo"):
        resp = client.post(
            "/api/v1/projects/git",
            headers=headers,
            json={"name": "Unsafe", "repo_url": bad_url},
        )
        assert resp.status_code == 400


def test_idor_protection_blocks_other_user(client: TestClient) -> None:
    """Пользователь B не может просматривать или удалять проект пользователя A (403)."""
    headers_a = _register_and_get_headers(client, "user_a@tulsu.ru")
    headers_b = _register_and_get_headers(client, "user_b@tulsu.ru")
    archive = _make_zip_bytes({"mod.py": b"def f():\n    return 1\n"})

    created = client.post(
        "/api/v1/projects/upload",
        headers=headers_a,
        data={"name": "Private A"},
        files={"file": ("a.zip", archive, "application/zip")},
    )
    project_id = created.json()["id"]

    assert client.get(f"/api/v1/projects/{project_id}", headers=headers_b).status_code == 403
    assert client.get(f"/api/v1/projects/{project_id}/download", headers=headers_b).status_code == 403
    assert client.delete(f"/api/v1/projects/{project_id}", headers=headers_b).status_code == 403
    assert client.delete(f"/api/v1/projects/{project_id}", headers=headers_a).status_code == 204


def test_download_project_zip_returns_current_files(client: TestClient) -> None:
    """Владелец может скачать ZIP-архив с актуальным исходным кодом проекта."""
    headers = _register_and_get_headers(client, "downloader@tulsu.ru")
    archive = _make_zip_bytes({"pkg/app.py": b"def hello():\n    return 'ok'\n"})

    created = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "Downloadable"},
        files={"file": ("app.zip", archive, "application/zip")},
    )
    assert created.status_code == 201
    project_id = created.json()["id"]

    resp = client.get(f"/api/v1/projects/{project_id}/download", headers=headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(resp.content), "r") as zf:
        assert "pkg/app.py" in zf.namelist()
        assert zf.read("pkg/app.py") == b"def hello():\n    return 'ok'\n"
