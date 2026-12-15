"""Модульные и интеграционные тесты каркаса FastAPI и аутентификации (FR-01, FR-12, NFR-02)."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_healthcheck(client: TestClient) -> None:
    """Проверяет доступность служебного эндпоинта /health."""
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_register_login_and_me_flow(client: TestClient) -> None:
    """Проверяет полный сценарий: регистрация -> вход -> получение профиля по JWT."""
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "student@tulsu.ru", "password": "StrongPassword123"},
    )
    assert reg.status_code == 201
    reg_data = reg.json()
    assert reg_data["email"] == "student@tulsu.ru"
    assert "password_hash" not in reg_data

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "student@tulsu.ru", "password": "StrongPassword123"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    assert token

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "student@tulsu.ru"


def test_duplicate_email_rejected(client: TestClient) -> None:
    """Повторная регистрация того же email возвращает 409 Conflict."""
    payload = {"email": "dup@tulsu.ru", "password": "StrongPassword123"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    second = client.post("/api/v1/auth/register", json=payload)
    assert second.status_code == 409


def test_weak_password_validation(client: TestClient) -> None:
    """Слишком короткий пароль отклоняется валидацией Pydantic (422)."""
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": "weak@tulsu.ru", "password": "123"},
    )
    assert resp.status_code == 422


def test_wrong_password_and_missing_token(client: TestClient) -> None:
    """Неверный пароль и отсутствие токена возвращают 401 Unauthorized."""
    client.post(
        "/api/v1/auth/register",
        json={"email": "user@tulsu.ru", "password": "StrongPassword123"},
    )
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "user@tulsu.ru", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    no_token = client.get("/api/v1/auth/me")
    assert no_token.status_code == 401

    bad_token = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
    assert bad_token.status_code == 401


def test_login_rate_limit(client: TestClient) -> None:
    """Превышение лимита попыток входа блокируется кодом 429 Too Many Requests."""
    for _ in range(10):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": "brute@tulsu.ru", "password": "wrong"},
        )
        assert resp.status_code == 401

    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "brute@tulsu.ru", "password": "wrong"},
    )
    assert blocked.status_code == 429
