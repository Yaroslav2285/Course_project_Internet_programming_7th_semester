"""Дымовой тест (smoke test) развёрнутого Docker-стека.

Проверяет сквозную работоспособность через точку входа Nginx (http://127.0.0.1:8080):
1) GET /health
2) POST /api/v1/auth/register + /login
3) POST /api/v1/projects/upload (тестовый ZIP с legacy-кодом)
4) POST /api/v1/projects/{id}/analyze
5) GET /api/v1/runs/{run_id}/findings
6) GET /api/v1/runs/{run_id}/report?format=json и format=pdf
"""

from __future__ import annotations

import io
import os
import time
import zipfile

import httpx

BASE_URL = os.getenv("SMOKE_BASE_URL", "http://127.0.0.1:8080")


def main() -> None:
    """Выполняет полный сквозной сценарий проверки API через Nginx."""
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as client:
        # 1. Healthcheck
        health = client.get("/health")
        assert health.status_code == 200, f"/health failed: {health.status_code}"
        print(f"[OK] GET /health -> {health.json()}")

        # 2. Регистрация и вход
        email = f"smoke_{int(time.time())}@tulsu.ru"
        password = "SmokePassword123!"
        reg = client.post("/api/v1/auth/register", json={"email": email, "password": password})
        assert reg.status_code == 201, f"register failed: {reg.text}"
        login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200, f"login failed: {login.text}"
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        print(f"[OK] Auth register & login -> {email}")

        # 3. Загрузка ZIP-архива
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(
                "legacy_sample.py",
                b"import os\n\ndef calc(a, b, c, d, e, f):\n    return a + b + c + d + e + f\n",
            )
        upload = client.post(
            "/api/v1/projects/upload",
            headers=headers,
            data={"name": "Smoke Legacy Project"},
            files={"file": ("smoke.zip", buf.getvalue(), "application/zip")},
        )
        assert upload.status_code == 201, f"upload failed: {upload.text}"
        project_id = upload.json()["id"]
        print(f"[OK] Upload ZIP -> project_id={project_id}")

        # 4. Запуск анализа
        run_resp = client.post(f"/api/v1/projects/{project_id}/analyze", headers=headers)
        assert run_resp.status_code == 200, f"analyze failed: {run_resp.text}"
        run_id = run_resp.json()["id"]
        print(f"[OK] Analyze project -> run_id={run_id}, model={run_resp.json()['model_version']}")

        # 5. Получение находок
        findings = client.get(f"/api/v1/runs/{run_id}/findings", headers=headers)
        assert findings.status_code == 200 and len(findings.json()) >= 2
        print(f"[OK] Findings count -> {len(findings.json())}")

        # 6. Экспорт отчётов JSON и PDF
        rep_json = client.get(f"/api/v1/runs/{run_id}/report?format=json", headers=headers)
        assert rep_json.status_code == 200
        rep_pdf = client.get(f"/api/v1/runs/{run_id}/report?format=pdf", headers=headers)
        assert rep_pdf.status_code == 200 and rep_pdf.content.startswith(b"%PDF-1.4")
        print(f"[OK] Export reports -> JSON ({len(rep_json.content)} B), PDF ({len(rep_pdf.content)} B)")

    print("SMOKE TEST PASSED SUCCESSFULLY!")


if __name__ == "__main__":
    main()
