"""Pydantic-схемы валидации запросов и ответов модуля аутентификации."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserRegisterRequest(BaseModel):
    """Входные данные для регистрации нового пользователя."""

    email: EmailStr
    password: str = Field(
        min_length=8,
        max_length=128,
        description="Пароль длиной не менее 8 символов.",
    )


class UserLoginRequest(BaseModel):
    """Входные данные для входа в систему."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    """Безопасное представление пользователя (без хеша пароля)."""

    id: str
    email: EmailStr
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    """Ответ при успешной аутентификации."""

    access_token: str
    token_type: str = "bearer"
