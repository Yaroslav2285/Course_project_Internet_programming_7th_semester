"""Точка входа FastAPI-приложения системы автоматического рефакторинга."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.v1.analysis import router as analysis_router
from backend.app.api.v1.auth import router as auth_router
from backend.app.api.v1.projects import router as projects_router
from backend.app.api.v1.reports import router as reports_router
from backend.app.core.config import get_settings


def create_app() -> FastAPI:
    """Фабрика FastAPI-приложения для удобного запуска и тестирования."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/health", tags=["system"])
    def healthcheck() -> dict:
        """Эндпоинт проверки жизнеспособности сервиса (используется Docker/CI)."""
        return {"status": "ok", "env": settings.app_env}

    application.include_router(auth_router, prefix="/api/v1")
    application.include_router(projects_router, prefix="/api/v1")
    application.include_router(analysis_router, prefix="/api/v1")
    application.include_router(reports_router, prefix="/api/v1")
    return application


app = create_app()
