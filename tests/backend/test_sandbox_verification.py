"""Тесты Docker-песочницы, применения патчей и автоматического отката (FR-08, FR-09)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.api.v1.analysis import get_sandbox_verifier
from backend.app.core.config import get_settings
from backend.app.services.sandbox import SandboxVerifier, VerificationResult


class _FakeVerifier(SandboxVerifier):
    """Тестовый дублёр песочницы с предсказуемым результатом верификации."""

    def __init__(self, result: VerificationResult) -> None:
        self._result = result

    def run_tests(self, project_dir: Path, timeout_seconds: int | None = None) -> VerificationResult:
        return self._result


def _setup_project_with_patch(
    client: TestClient, email: str, source_bytes: bytes
) -> tuple[dict[str, str], str, str, Path]:
    """Регистрирует пользователя, загружает проект, запускает анализ и возвращает patch_id."""
    client.post("/api/v1/auth/register", json={"email": email, "password": "StrongPassword123"})
    token = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "StrongPassword123"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mod.py", source_bytes)

    proj = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "SandboxDemo"},
        files={"file": ("demo.zip", buf.getvalue(), "application/zip")},
    ).json()

    run = client.post(f"/api/v1/projects/{proj['id']}/analyze", headers=headers).json()
    findings = client.get(f"/api/v1/runs/{run['id']}/findings", headers=headers).json()
    patch = next(f["patch"] for f in findings if f["patch"] is not None)
    storage_file = get_settings().storage_dir / proj["id"] / "mod.py"
    return headers, patch["id"], run["id"], storage_file


def test_sandbox_docker_command_has_all_security_flags(tmp_path: Path) -> None:
    """Проверяет наличие всех обязательных флагов изоляции Docker из модели угроз."""
    cmd = SandboxVerifier().build_docker_command(tmp_path, "kr-sandbox-test")
    assert "--rm" in cmd
    assert "--network" in cmd and "none" in cmd
    assert "--read-only" in cmd
    assert "--cap-drop" in cmd and "ALL" in cmd
    assert "--security-opt" in cmd and "no-new-privileges" in cmd
    assert "--user" in cmd and "10001:10001" in cmd
    assert "--pids-limit" in cmd and "128" in cmd
    assert any(arg.startswith("/tmp:rw,noexec,nosuid") for arg in cmd)


def test_apply_patch_succeeds_and_updates_metrics(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """При успешном прохождении тестов патч применяется и пересчитываются metrics_after."""
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_path / "projects")
    fake = _FakeVerifier(
        VerificationResult(sandbox_status="passed", exit_code=0, duration_ms=120, output_log="1 passed")
    )
    client.app.dependency_overrides[get_sandbox_verifier] = lambda: fake

    src = b"import unused_mod\n\ndef ok():\n    return 1\n"
    headers, patch_id, _, mod_file = _setup_project_with_patch(client, "pass@tulsu.ru", src)

    resp = client.post(f"/api/v1/patches/{patch_id}/apply", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["patch"]["status"] == "applied"
    assert body["verification"]["sandbox_status"] == "passed"
    assert body["metrics_after"] is not None
    assert "unused_mod" not in mod_file.read_text(encoding="utf-8")

    # Повторное применение уже применённого патча запрещено (409)
    again = client.post(f"/api/v1/patches/{patch_id}/apply", headers=headers)
    assert again.status_code == 409

    # Журнал верификации доступен владельцу
    logs = client.get(f"/api/v1/patches/{patch_id}/logs", headers=headers)
    assert logs.status_code == 200
    assert len(logs.json()) == 1


def test_apply_patch_rolls_back_on_test_failure(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """При падении тестов в песочнице файл откатывается, а патч получает статус rolled_back."""
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_path / "projects")
    fake = _FakeVerifier(
        VerificationResult(
            sandbox_status="failed",
            exit_code=1,
            duration_ms=250,
            output_log="1 failed: AssertionError",
        )
    )
    client.app.dependency_overrides[get_sandbox_verifier] = lambda: fake

    src = b"import unused_mod\n\ndef ok():\n    return 1\n"
    headers, patch_id, _, mod_file = _setup_project_with_patch(client, "fail@tulsu.ru", src)

    resp = client.post(f"/api/v1/patches/{patch_id}/apply", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["patch"]["status"] == "rolled_back"
    assert body["verification"]["sandbox_status"] == "failed"
    assert body["metrics_after"] is None
    # Исходное содержимое файла полностью восстановлено
    assert mod_file.read_text(encoding="utf-8") == src.decode("utf-8")


def test_apply_patch_idor_blocked(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Чужой пользователь не может применить патч или прочитать его логи (403)."""
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_path / "projects")
    src = b"import unused_mod\n\ndef ok():\n    return 1\n"
    _, patch_id, _, _ = _setup_project_with_patch(client, "owner_p@tulsu.ru", src)

    client.post(
        "/api/v1/auth/register",
        json={"email": "intruder@tulsu.ru", "password": "StrongPassword123"},
    )
    token_b = client.post(
        "/api/v1/auth/login",
        json={"email": "intruder@tulsu.ru", "password": "StrongPassword123"},
    ).json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    assert client.post(f"/api/v1/patches/{patch_id}/apply", headers=headers_b).status_code == 403
    assert client.get(f"/api/v1/patches/{patch_id}/logs", headers=headers_b).status_code == 403
