"""Маршруты экспорта отчётов (JSON/PDF) и безопасного чтения исходных файлов проекта."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.db.models import AnalysisRun, Project, User
from backend.app.db.session import get_db
from backend.app.services.reports import build_json_report, build_pdf_report

router = APIRouter(tags=["reports"])


@router.get("/runs/{run_id}/report")
def export_run_report(
    run_id: str,
    report_format: str = Query(default="json", alias="format", pattern="^(json|pdf)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Экспортирует отчёт по запуску анализа в формате JSON или PDF (с защитой от IDOR)."""
    run = db.query(AnalysisRun).filter(AnalysisRun.id == run_id).first()
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Запуск анализа не найден.",
        )
    if run.project.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ к отчёту чужого проекта запрещён.",
        )

    if report_format == "pdf":
        pdf_bytes = build_pdf_report(run)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="report_{run.id[:8]}.pdf"',
            },
        )

    return JSONResponse(content=build_json_report(run))


@router.get("/projects/{project_id}/files/content")
def read_project_file_content(
    project_id: str,
    path: str = Query(..., min_length=1, max_length=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Безопасно возвращает текст исходного файла проекта для просмотра в веб-интерфейсе."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Проект не найден.")
    if project.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ к файлам чужого проекта запрещён.",
        )

    base_dir = Path(project.storage_path).resolve()
    target = (base_dir / path).resolve()
    # Защита от path traversal при запросе произвольных путей
    if not target.is_relative_to(base_dir) or not target.is_file():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Недопустимый путь к файлу проекта.",
        )

    return {"file_path": path, "content": target.read_text(encoding="utf-8", errors="replace")}
