"""Маршруты запуска статического/ML-анализа, истории запусков и фильтрации находок."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.db.models import (
    AnalysisRun,
    CodeFinding,
    Project,
    RefactoringPatch,
    User,
    VerificationLog,
)
from backend.app.db.session import get_db
from backend.app.schemas.analysis import (
    AnalysisRunResponse,
    FindingResponse,
    PatchApplyResponse,
    PatchResponse,
    VerificationLogResponse,
)
from backend.app.services.analyzer import StaticAnalyzerService
from backend.app.services.ml_service import get_ml_prioritizer
from backend.app.services.patch_applier import apply_patch_with_verification
from backend.app.services.refactoring import RefactoringEngine
from backend.app.services.sandbox import SandboxVerifier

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
    refactor_engine = RefactoringEngine()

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

    source_cache: dict[str, str] = {}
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
        db.flush()

        # Генерируем unified diff для поддерживаемых видов рефакторинга
        if candidate.file_path not in source_cache:
            full_path = project_dir / candidate.file_path
            source_cache[candidate.file_path] = (
                full_path.read_text(encoding="utf-8") if full_path.exists() else ""
            )
        src_text = source_cache[candidate.file_path]
        if src_text:
            proposal = refactor_engine.propose_patch(
                source=src_text,
                file_path=candidate.file_path,
                smell_type=candidate.smell_type,
                symbol_name=candidate.symbol_name,
            )
            if proposal is not None:
                db.add(
                    RefactoringPatch(
                        finding_id=finding.id,
                        refactoring_type=proposal.refactoring_type,
                        unified_diff=proposal.unified_diff,
                        status="pending",
                    )
                )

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


@router.post("/patches/{patch_id}/reject", response_model=PatchResponse)
def reject_patch(
    patch_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RefactoringPatch:
    """Отклоняет предложенный патч рефакторинга (с проверкой владельца проекта)."""
    patch = db.query(RefactoringPatch).filter(RefactoringPatch.id == patch_id).first()
    if patch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Патч рефакторинга не найден.",
        )
    if patch.finding.run.project.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ к патчу чужого проекта запрещён.",
        )

    patch.status = "rejected"
    db.commit()
    db.refresh(patch)
    return patch


def get_sandbox_verifier() -> SandboxVerifier:
    """Фабрика SandboxVerifier (удобно подменять в модульных тестах через Depends)."""
    return SandboxVerifier()


@router.post("/patches/{patch_id}/apply", response_model=PatchApplyResponse)
def apply_patch(
    patch_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    verifier: SandboxVerifier = Depends(get_sandbox_verifier),
) -> PatchApplyResponse:
    """Применяет патч, верифицирует в Docker-песочнице и откатывает при ошибке."""
    patch = db.query(RefactoringPatch).filter(RefactoringPatch.id == patch_id).first()
    if patch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Патч рефакторинга не найден.",
        )

    finding = patch.finding
    run = finding.run
    project = run.project
    if project.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ к патчу чужого проекта запрещён.",
        )

    if patch.status == "applied":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Патч уже был успешно применён.",
        )

    project_dir = Path(project.storage_path)
    applied_ok, result = apply_patch_with_verification(
        project_dir=project_dir,
        rel_file_path=finding.file_path,
        unified_diff=patch.unified_diff,
        verifier=verifier,
    )

    # Если файл сместился после другого патча в этом же запуске, перегенерируем diff по актуальному коду
    if not applied_ok and result.sandbox_status == "syntax_error":
        target_path = (project_dir / finding.file_path).resolve()
        if target_path.is_relative_to(project_dir.resolve()) and target_path.is_file():
            fresh_source = target_path.read_text(encoding="utf-8")
            fresh_proposal = RefactoringEngine().propose_patch(
                source=fresh_source,
                file_path=finding.file_path,
                smell_type=finding.smell_type,
                symbol_name=finding.symbol_name,
            )
            if fresh_proposal is not None:
                patch.unified_diff = fresh_proposal.unified_diff
                applied_ok, result = apply_patch_with_verification(
                    project_dir=project_dir,
                    rel_file_path=finding.file_path,
                    unified_diff=patch.unified_diff,
                    verifier=verifier,
                )

    log_entry = VerificationLog(
        patch_id=patch.id,
        sandbox_status=result.sandbox_status,
        exit_code=result.exit_code,
        duration_ms=result.duration_ms,
        output_log=result.output_log,
    )
    db.add(log_entry)

    if applied_ok:
        patch.status = "applied"
        # Пересчитываем сводные метрики проекта после успешного рефакторинга
        updated_report = StaticAnalyzerService().analyze_project(project_dir)
        run.metrics_after = updated_report.metrics_summary
    else:
        patch.status = "rolled_back"

    db.commit()
    db.refresh(patch)
    db.refresh(log_entry)
    db.refresh(run)

    return PatchApplyResponse(
        patch=PatchResponse.model_validate(patch),
        verification=VerificationLogResponse.model_validate(log_entry),
        metrics_after=run.metrics_after,
    )


@router.get("/patches/{patch_id}/logs", response_model=list[VerificationLogResponse])
def list_patch_logs(
    patch_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VerificationLog]:
    """Возвращает историю логов верификации для указанного патча."""
    patch = db.query(RefactoringPatch).filter(RefactoringPatch.id == patch_id).first()
    if patch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Патч не найден.")
    if patch.finding.run.project.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ к логам чужого проекта запрещён.",
        )
    return (
        db.query(VerificationLog)
        .filter(VerificationLog.patch_id == patch.id)
        .order_by(VerificationLog.created_at.desc())
        .all()
    )
