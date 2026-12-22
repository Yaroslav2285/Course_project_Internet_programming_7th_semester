"""Маршруты управления проектами: список, безопасная загрузка ZIP, Git-импорт, удаление."""

from __future__ import annotations

import io
import shutil
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.db.models import Project, User
from backend.app.db.session import get_db
from backend.app.schemas.project import ProjectGitImportRequest, ProjectResponse
from backend.app.services.upload import clone_public_git_repo, save_uploaded_zip

router = APIRouter(prefix="/projects", tags=["projects"])


def _get_owned_project(db: Session, project_id: str, current_user: User) -> Project:
    """Возвращает проект с проверкой владельца (защита от IDOR)."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Проект не найден.",
        )
    if project.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ к чужому проекту запрещён.",
        )
    return project


@router.get("", response_model=list[ProjectResponse])
def list_projects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Project]:
    """Возвращает список проектов текущего авторизованного пользователя."""
    return (
        db.query(Project)
        .filter(Project.owner_id == current_user.id)
        .order_by(Project.created_at.desc())
        .all()
    )


@router.post("/upload", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def upload_project_zip(
    name: str = Form(..., min_length=1, max_length=150),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Project:
    """Принимает и безопасно распаковывает ZIP-архив legacy-проекта."""
    project_id, project_dir = save_uploaded_zip(file)
    project = Project(
        id=project_id,
        owner_id=current_user.id,
        name=name.strip(),
        source_type="zip",
        source_url=None,
        storage_path=str(project_dir),
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.post("/git", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def import_project_git(
    payload: ProjectGitImportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Project:
    """Клонирует публичный HTTPS Git-репозиторий и регистрирует проект в БД."""
    project_id, project_dir = clone_public_git_repo(payload.repo_url)
    project = Project(
        id=project_id,
        owner_id=current_user.id,
        name=payload.name.strip(),
        source_type="git",
        source_url=payload.repo_url.strip(),
        storage_path=str(project_dir),
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Project:
    """Возвращает метаданные одного проекта (только для владельца)."""
    return _get_owned_project(db, project_id, current_user)


@router.get("/{project_id}/download")
def download_project_zip(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Упаковывает актуальный (обновлённый) код проекта в ZIP-архив для скачивания."""
    project = _get_owned_project(db, project_id, current_user)
    project_dir = Path(project.storage_path).resolve()
    if not project_dir.exists() or not project_dir.is_dir():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Файлы проекта на сервере не найдены.",
        )

    excluded = {"__pycache__", ".pytest_cache", ".git", ".venv", "venv"}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(project_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel_parts = file_path.relative_to(project_dir).parts
            if any(part in excluded for part in rel_parts):
                continue
            zf.write(file_path, arcname="/".join(rel_parts))

    filename = f"project_{project.id[:8]}_refactored.zip"
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Удаляет проект из БД и очищает его файлы на диске."""
    project = _get_owned_project(db, project_id, current_user)
    storage_path = Path(project.storage_path)
    db.delete(project)
    db.commit()
    if storage_path.exists():
        shutil.rmtree(storage_path, ignore_errors=True)
