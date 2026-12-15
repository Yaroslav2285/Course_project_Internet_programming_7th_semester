"""Сервис безопасной загрузки, распаковки и хранения legacy-проектов.

Реализует меры защиты из модели угроз (таблица 7):
- лимит размера входного ZIP-архива, общего распакованного объёма, числа файлов
  и коэффициента сжатия (защита от zip-bomb);
- проверка канонического пути каждого элемента (защита от path traversal);
- запрет символических ссылок внутри архива;
- валидация Git URL (только https://, запрет локальных адресов / SSRF).
"""

from __future__ import annotations

import ipaddress
import shutil
import stat
import subprocess
import tempfile
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from fastapi import HTTPException, UploadFile, status

from backend.app.core.config import get_settings

# Жёсткие лимиты безопасности при распаковке архивов
MAX_EXTRACTED_BYTES = 50 * 1024 * 1024  # 50 МБ
MAX_ARCHIVE_FILES = 500
MAX_COMPRESSION_RATIO = 100.0
ALLOWED_ZIP_CONTENT_TYPES = {
    "application/zip",
    "application/x-zip-compressed",
    "application/octet-stream",
    "multipart/form-data",
}


def _is_safe_public_https_url(repo_url: str) -> bool:
    """Проверяет, что URL использует HTTPS и не указывает на локальный/приватный хост."""
    parsed = urlparse(repo_url.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        return False

    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        return False

    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False
    except ValueError:
        # Обычное доменное имя — допустимо
        pass

    return True


def _validate_and_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    """Проверяет ZIP-архив на безопасность и извлекает файлы в dest_dir."""
    if not zipfile.is_zipfile(zip_path):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Загруженный файл не является корректным ZIP-архивом.",
        )

    dest_resolved = dest_dir.resolve()
    total_extracted = 0
    file_count = 0

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ARCHIVE_FILES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Слишком много файлов в архиве (лимит: {MAX_ARCHIVE_FILES}).",
                )

            for info in infos:
                # Блокируем символические ссылки внутри архива (Unix mode)
                unix_mode = info.external_attr >> 16
                if stat.S_ISLNK(unix_mode):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Символические ссылки в архиве запрещены.",
                    )

                # Проверка path traversal: запрещаем абсолютные пути и выход за dest_dir
                raw_name = info.filename.replace("\\", "/")
                if raw_name.startswith("/") or ":" in raw_name.split("/")[0]:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Обнаружен недопустимый путь в архиве (path traversal).",
                    )

                target_path = (dest_dir / raw_name).resolve()
                if not target_path.is_relative_to(dest_resolved):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Обнаружен выход за пределы каталога проекта (path traversal).",
                    )

                if info.is_dir():
                    target_path.mkdir(parents=True, exist_ok=True)
                    continue

                # Проверка zip-bomb по общему объёму и коэффициенту сжатия
                file_count += 1
                total_extracted += info.file_size
                if total_extracted > MAX_EXTRACTED_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Превышен допустимый объём распакованного архива (zip-bomb).",
                    )

                if info.compress_size > 0:
                    ratio = info.file_size / info.compress_size
                    if ratio > MAX_COMPRESSION_RATIO and info.file_size > 1024 * 1024:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Подозрительно высокая степень сжатия архива (zip-bomb).",
                        )

                target_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, target_path.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=64 * 1024)
    except zipfile.BadZipFile as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Повреждённый ZIP-архив.",
        ) from exc


def _ensure_contains_python_files(project_dir: Path) -> None:
    """Проверяет, что в проекте присутствует хотя бы один файл .py."""
    if not any(project_dir.rglob("*.py")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="В загруженном проекте не найдено ни одного файла с расширением .py.",
        )


def save_uploaded_zip(upload: UploadFile, storage_root: Path | None = None) -> tuple[str, Path]:
    """Валидирует и безопасно распаковывает загруженный ZIP-архив проекта."""
    settings = get_settings()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    root = (storage_root or settings.storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)

    filename = (upload.filename or "").lower()
    if not filename.endswith(".zip"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Допускается загрузка только архивов с расширением .zip.",
        )

    if upload.content_type and upload.content_type not in ALLOWED_ZIP_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Недопустимый MIME-тип файла: {upload.content_type}.",
        )

    project_id = str(uuid.uuid4())
    project_dir = root / project_id
    project_dir.mkdir(parents=True, exist_ok=True)

    tmp_zip: Path | None = None
    try:
        # Потоковое чтение с жёстким контролем максимального размера
        with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp:
            tmp_zip = Path(tmp.name)
            written = 0
            while chunk := upload.file.read(64 * 1024):
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Размер архива превышает лимит {settings.max_upload_size_mb} МБ.",
                    )
                tmp.write(chunk)

        _validate_and_extract_zip(tmp_zip, project_dir)
        _ensure_contains_python_files(project_dir)
        return project_id, project_dir
    except Exception:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise
    finally:
        if tmp_zip is not None and tmp_zip.exists():
            tmp_zip.unlink(missing_ok=True)


def clone_public_git_repo(repo_url: str, storage_root: Path | None = None) -> tuple[str, Path]:
    """Безопасно клонирует публичный HTTPS Git-репозиторий с глубиной 1."""
    if not _is_safe_public_https_url(repo_url):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Разрешены только публичные HTTPS-ссылки на Git-репозитории.",
        )

    settings = get_settings()
    root = (storage_root or settings.storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)

    project_id = str(uuid.uuid4())
    project_dir = root / project_id

    try:
        result = subprocess.run(
            ["git", "clone", "--depth", "1", "--no-local", repo_url.strip(), str(project_dir)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if result.returncode != 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Не удалось клонировать репозиторий. Проверьте URL и публичный доступ.",
            )

        # Удаляем служебный каталог .git для экономии места и безопасности
        shutil.rmtree(project_dir / ".git", ignore_errors=True)
        _ensure_contains_python_files(project_dir)
        return project_id, project_dir
    except subprocess.TimeoutExpired as exc:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Превышено время ожидания при клонировании репозитория.",
        ) from exc
    except Exception:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise
