"""Модуль криптографической безопасности: хеширование паролей и JWT.

Использует Argon2id (argon2-cffi) для стойкого хеширования паролей и
PyJWT для создания и проверки токенов доступа, а также простой ограничитель
частоты запросов (rate limiter) на вход в систему.
"""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from time import monotonic

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from backend.app.core.config import get_settings

# Параметры Argon2id по умолчанию соответствуют рекомендациям OWASP
_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Вычисляет криптографический хеш пароля с уникальной солью."""
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Проверяет соответствие пароля сохранённому хешу Argon2."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False


def create_access_token(subject: str, expires_minutes: int | None = None) -> str:
    """Генерирует подписанный JWT-токен доступа для пользователя."""
    settings = get_settings()
    expire_delta = timedelta(
        minutes=expires_minutes or settings.jwt_access_token_expire_minutes
    )
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "iat": now,
        "exp": now + expire_delta,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Проверяет подпись и срок действия JWT, возвращая полезную нагрузку."""
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )


class InMemoryRateLimiter:
    """Ограничитель частоты запросов по ключу (IP или email) в скользящем окне."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(self, key: str, max_attempts: int, window_seconds: int) -> bool:
        """Возвращает True, если лимит не превышен, и фиксирует текущую попытку."""
        now = monotonic()
        bucket = self._hits[key]

        # Удаляем устаревшие отметки времени за пределами окна
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()

        if len(bucket) >= max_attempts:
            return False

        bucket.append(now)
        return True

    def reset(self) -> None:
        """Очищает историю попыток (используется в модульных тестах)."""
        self._hits.clear()


login_rate_limiter = InMemoryRateLimiter()
