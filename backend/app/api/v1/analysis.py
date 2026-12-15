"""Маршруты запуска статического/ML-анализа, истории запусков и фильтрации находок."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.db.models import AnalysisRun, CodeFinding, Project, User
from backend.app.db.session import get_db
from backend.app.schemas.analysis import AnalysisRunResponse, FindingResponse
from backend.app.services.analyzer import StaticAnalyzerService
from backend.app.services.ml_service import get_ml_prioritizer

router = APIRouter(tags=["analysis"])


def _get_owned_project(db: Session, project_id: str, current_user: User) -> Project:
    """Возвращает проект с проверкой владельца (защита от IDOR)."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Проект не найден.")
    if project.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ к чужому проекту запрещён.",
        )
    return project


def _get_owned_run(db: Session, run_id: str, current_user: User) -> AnalysisRun:
    """Возвращает запуск анализа с проверкой прав доступа владельца проекта."""
    run = db.query(AnalysisRun).filter(AnalysisRun.id == run_id).first()
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Запуск анализа не найден.",
        )
    if run.project.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ к результатам чужого проекта запрещён.",
        )
    return run


@router.post("/projects/{project_id}/analyze", response_model=AnalysisRunResponse)
def analyze_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalysisRun:
    """Выполняет статический анализ проекта, ML-приоритизацию и сохраняет результаты в БД."""
    project = _get_owned_project(db, project_id, current_user)
    project_dir = Path(project.storage_path)
    if not project_dir.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Каталог с исходным кодом проекта не найден на диске.",
        )

    analyzer = StaticAnalyzerService()
    report = analyzer.analyze_project(project_dir)
    prioritizer = get_ml_prioritizer()

    run = AnalysisRun(
        project_id=project.id,
        status="completed",
        metrics_before=report.metrics_summary,
        metrics_after=None,
        model_version=prioritizer.model_version,
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()

    for candidate in report.findings:
        pred = prioritizer.predict_one(candidate.feature_vector)
        finding = CodeFinding(
            run_id=run.id,
            file_path=candidate.file_path,
            symbol_name=candidate.symbol_name,
            start_line=candidate.start_line,
            end_line=candidate.end_line,
            smell_type=candidate.smell_type,
            feature_vector=candidate.feature_vector,
            ml_score=pred.ml_score,
            priority=pred.priority,
        )
        db.add(finding)

    db.commit()
    db.refresh(run)
    return run


@router.get("/projects/{project_id}/runs", response_model=list[AnalysisRunResponse])
def list_project_runs(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AnalysisRun]:
    """Возвращает историю запусков анализа для указанного проекта."""
    project = _get_owned_project(db, project_id, current_user)
    return (
        db.query(AnalysisRun)
        .filter(AnalysisRun.project_id == project.id)
        .order_by(AnalysisRun.started_at.desc())
        .all()
    )


@router.get("/runs/{run_id}/findings", response_model=list[FindingResponse])
def list_run_findings(
    run_id: str,
    smell_type: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    file_path: str | None = Query(default=None),
    sort: str = Query(default="score_desc", pattern="^(score_desc|score_asc|line_asc)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CodeFinding]:
    """Возвращает отфильтрованный и отсортированный список запахов кода для запуска."""
    run = _get_owned_run(db, run_id, current_user)
    query = db.query(CodeFinding).filter(CodeFinding.run_id == run.id)

    if smell_type:
        query = query.filter(CodeFinding.smell_type == smell_type)
    if priority:
        query = query.filter(CodeFinding.priority == priority)
    if file_path:
        query = query.filter(CodeFinding.file_path == file_path)

    if sort == "score_asc":
        query = query.order_by(CodeFinding.ml_score.asc())
    elif sort == "line_asc":
        query = query.order_by(CodeFinding.file_path.asc(), CodeFinding.start_line.asc())
    else:
        query = query.order_by(CodeFinding.ml_score.desc())

    return query.all()
