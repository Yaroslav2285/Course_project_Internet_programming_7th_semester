"""Негативные тесты песочницы/безопасности и сквозной тест на контрольном проекте /sample_legacy."""

from __future__ import annotations

import io
import subprocess
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.app.api.v1.analysis import get_sandbox_verifier
from backend.app.core.config import get_settings
from backend.app.services.sandbox import MAX_LOG_CHARS, SandboxVerifier, VerificationResult


def test_sandbox_run_tests_statuses_and_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Проверяет все ветки SandboxVerifier.run_tests: passed, no_tests, failed, timeout, unavailable."""
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    verifier = SandboxVerifier()

    # 1. Успешное прохождение + усечение сверхдлинного лога
    mock_ok = MagicMock(returncode=0, stdout="A" * (MAX_LOG_CHARS + 500), stderr="")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: mock_ok)
    res_ok = verifier.run_tests(tmp_path)
    assert res_ok.sandbox_status == "passed"
    assert res_ok.exit_code == 0
    assert res_ok.output_log.endswith("...[вывод усечён]")

    # 2. Код 5 (pytest не нашёл тестов)
    mock_no_tests = MagicMock(returncode=5, stdout="no tests ran", stderr="")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: mock_no_tests)
    res_no = verifier.run_tests(tmp_path)
    assert res_no.sandbox_status == "no_tests"

    # 3. Падение тестов (код 1)
    mock_fail = MagicMock(returncode=1, stdout="1 failed", stderr="")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: mock_fail)
    res_fail = verifier.run_tests(tmp_path)
    assert res_fail.sandbox_status == "failed"

    # 4. Таймаут -> принудительный docker kill
    kill_calls: list[list[str]] = []

    def _timeout_run(cmd, *args, **kwargs):
        if cmd[:2] == ["docker", "run"]:
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=1)
        kill_calls.append(cmd)
        return MagicMock(returncode=0)

    monkeypatch.setattr(subprocess, "run", _timeout_run)
    res_to = verifier.run_tests(tmp_path, timeout_seconds=1)
    assert res_to.sandbox_status == "timeout"
    assert res_to.exit_code == 124
    assert len(kill_calls) == 1 and kill_calls[0][:2] == ["docker", "kill"]

    # 5. Docker CLI отсутствует -> безопасный отказ sandbox_unavailable
    def _no_docker(*args, **kwargs):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(subprocess, "run", _no_docker)
    res_unavail = verifier.run_tests(tmp_path)
    assert res_unavail.sandbox_status == "sandbox_unavailable"


def test_upload_rejects_zip_bomb_and_symlink(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Проверяет блокировку zip-bomb (высокий коэффициент сжатия) и символических ссылок."""
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_path / "projects")
    client.post(
        "/api/v1/auth/register", json={"email": "sec@tulsu.ru", "password": "StrongPassword123"}
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": "sec@tulsu.ru", "password": "StrongPassword123"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Zip-bomb: 2 МБ нулей сжимаются в ~2 КБ (коэффициент > 100x)
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bomb.py", b"\x00" * (2 * 1024 * 1024))
    bomb_resp = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "Bomb"},
        files={"file": ("bomb.zip", bomb_buf.getvalue(), "application/zip")},
    )
    assert bomb_resp.status_code == 400
    assert "zip-bomb" in bomb_resp.json()["detail"].lower()

    # 2. Символическая ссылка внутри ZIP (Unix mode 0o120777)
    link_buf = io.BytesIO()
    with zipfile.ZipFile(link_buf, "w") as zf:
        info = zipfile.ZipInfo("link.py")
        info.external_attr = 0o120777 << 16
        zf.writestr(info, "/etc/passwd")
    link_resp = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "Symlink"},
        files={"file": ("link.zip", link_buf.getvalue(), "application/zip")},
    )
    assert link_resp.status_code == 400


def test_end_to_end_sample_legacy_project(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Контрольный пример /sample_legacy: загрузка -> 6 запахов -> патч -> метрики -> отчёты."""
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_path / "projects")

    class _PassVerifier(SandboxVerifier):
        def run_tests(self, project_dir: Path, timeout_seconds: int | None = None) -> VerificationResult:
            return VerificationResult("passed", 0, 95, "5 passed in 0.05s")

    client.app.dependency_overrides[get_sandbox_verifier] = lambda: _PassVerifier()

    client.post(
        "/api/v1/auth/register", json={"email": "sample@tulsu.ru", "password": "StrongPassword123"}
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": "sample@tulsu.ru", "password": "StrongPassword123"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Упаковываем реальный каталог sample_legacy в ZIP
    sample_dir = Path("sample_legacy")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(sample_dir.rglob("*.py")):
            rel = str(file_path.relative_to(sample_dir)).replace("\\", "/")
            zf.writestr(rel, file_path.read_bytes())

    proj = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "Sample Legacy"},
        files={"file": ("sample_legacy.zip", buf.getvalue(), "application/zip")},
    )
    assert proj.status_code == 201
    project_id = proj.json()["id"]

    run = client.post(f"/api/v1/projects/{project_id}/analyze", headers=headers).json()
    run_id = run["id"]
    findings = client.get(f"/api/v1/runs/{run_id}/findings", headers=headers).json()

    smells = {f["smell_type"] for f in findings}
    assert {
        "dead_code",
        "deep_nesting",
        "long_parameter_list",
        "long_method",
        "god_class",
        "duplicate_code",
    }.issubset(smells)

    # Применяем патч удаления неиспользуемого импорта и проверяем снижение числа находок
    dead_patch = next(
        f["patch"] for f in findings if f["smell_type"] == "dead_code" and f["patch"] is not None
    )
    applied = client.post(f"/api/v1/patches/{dead_patch['id']}/apply", headers=headers)
    assert applied.status_code == 200
    assert applied.json()["patch"]["status"] == "applied"
    assert applied.json()["metrics_after"]["total_findings"] < run["metrics_before"]["total_findings"]

    # Проверяем экспорт обоих форматов отчёта
    assert client.get(f"/api/v1/runs/{run_id}/report?format=json", headers=headers).status_code == 200
    assert client.get(f"/api/v1/runs/{run_id}/report?format=pdf", headers=headers).status_code == 200


def test_sequential_multiple_patches_same_file(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Проверяет последовательное применение нескольких патчей к одному файлу без конфликта diff."""
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_path / "projects")

    class _PassVerifier(SandboxVerifier):
        def run_tests(self, project_dir: Path, timeout_seconds: int | None = None) -> VerificationResult:
            return VerificationResult("passed", 0, 50, "5 passed")

    client.app.dependency_overrides[get_sandbox_verifier] = lambda: _PassVerifier()

    client.post(
        "/api/v1/auth/register", json={"email": "seq@tulsu.ru", "password": "StrongPassword123"}
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": "seq@tulsu.ru", "password": "StrongPassword123"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    sample_dir = Path("sample_legacy")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(sample_dir.rglob("*.py")):
            rel = str(file_path.relative_to(sample_dir)).replace("\\", "/")
            zf.writestr(rel, file_path.read_bytes())

    proj = client.post(
        "/api/v1/projects/upload",
        headers=headers,
        data={"name": "SeqSample"},
        files={"file": ("seq.zip", buf.getvalue(), "application/zip")},
    ).json()

    run = client.post(f"/api/v1/projects/{proj['id']}/analyze", headers=headers).json()
    run_id = run["id"]
    findings = client.get(f"/api/v1/runs/{run_id}/findings", headers=headers).json()
    order_patches = [
        f["patch"] for f in findings if f["file_path"] == "orders.py" and f["patch"] is not None
    ]
    assert len(order_patches) >= 3

    applied_count = 0
    for patch in order_patches:
        res = client.post(f"/api/v1/patches/{patch['id']}/apply", headers=headers)
        assert res.status_code == 200
        if res.json()["patch"]["status"] == "applied":
            applied_count += 1

    assert applied_count >= 3
    report = client.get(f"/api/v1/runs/{run_id}/report?format=json", headers=headers).json()
    assert report["patch_summary"]["applied"] == applied_count
    assert report["metrics_after"]["total_findings"] < report["metrics_before"]["total_findings"]
