"""ORM-модели реляционной базы данных системы рефакторинга.

Соответствуют ER-диаграмме и таблице 5 раздела 3 пояснительной записки:
users, projects, analysis_runs, code_findings, refactoring_patches,
verification_logs.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base

# В PostgreSQL используется JSONB, а в SQLite (для unit-тестов) — стандартный JSON
JSONType = JSON().with_variant(JSONB, "postgresql")


def _utcnow() -> datetime:
    """Возвращает текущее время в UTC."""
    return datetime.now(UTC)


def _new_uuid() -> str:
    """Генерирует строковый UUIDv4 для первичных ключей."""
    return str(uuid.uuid4())


class User(Base):
    """Учётная запись пользователя системы."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    projects: Mapped[list[Project]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )


class Project(Base):
    """Загруженный пользователем legacy-проект на Python."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)  # zip | git
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    owner: Mapped[User] = relationship(back_populates="projects")
    analysis_runs: Mapped[list[AnalysisRun]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class AnalysisRun(Base):
    """Запуск статического и ML-анализа для конкретного проекта."""

    __tablename__ = "analysis_runs"
    __table_args__ = (Index("ix_analysis_runs_project_started", "project_id", "started_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    metrics_before: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    metrics_after: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped[Project] = relationship(back_populates="analysis_runs")
    findings: Mapped[list[CodeFinding]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class CodeFinding(Base):
    """Выявленный запах кода с вектором метрик и ML-оценкой приоритета."""

    __tablename__ = "code_findings"
    __table_args__ = (
        Index("ix_code_findings_run_score", "run_id", "ml_score"),
        Index("ix_code_findings_smell_type", "smell_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False
    )
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    symbol_name: Mapped[str] = mapped_column(String(200), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    smell_type: Mapped[str] = mapped_column(String(64), nullable=False)
    feature_vector: Mapped[dict] = mapped_column(JSONType, nullable=False)
    ml_score: Mapped[float] = mapped_column(Float, nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False)  # high | medium | low

    run: Mapped[AnalysisRun] = relationship(back_populates="findings")
    patch: Mapped[RefactoringPatch | None] = relationship(
        back_populates="finding", uselist=False, cascade="all, delete-orphan"
    )


class RefactoringPatch(Base):
    """Предложение по автоматическому рефакторингу в формате unified diff."""

    __tablename__ = "refactoring_patches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    finding_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("code_findings.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    refactoring_type: Mapped[str] = mapped_column(String(64), nullable=False)
    unified_diff: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="pending", nullable=False
    )  # pending | applied | rejected | rolled_back
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    finding: Mapped[CodeFinding] = relationship(back_populates="patch")
    verification_logs: Mapped[list[VerificationLog]] = relationship(
        back_populates="patch", cascade="all, delete-orphan"
    )


class VerificationLog(Base):
    """Журнал изолированного запуска тестов в Docker-песочнице."""

    __tablename__ = "verification_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    patch_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("refactoring_patches.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sandbox_status: Mapped[str] = mapped_column(String(32), nullable=False)
    exit_code: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    output_log: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    patch: Mapped[RefactoringPatch] = relationship(back_populates="verification_logs")
