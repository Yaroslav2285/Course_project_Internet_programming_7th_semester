"""Сервис изолированной верификации рефакторинга в Docker-песочнице.

Поддерживает два безопасных режима работы:
1) Через внутренний сервис worker и очередь Redis (SANDBOX_USE_REDIS_WORKER=true):
   публичный backend НЕ имеет доступа к docker.sock; он передаёт tar-архив копии
   проекта в Redis, а внутренний worker запускает одноразовый kr-sandbox:1.0.
2) Прямой запуск docker run на локальной машине разработчика (SANDBOX_USE_REDIS_WORKER=false).
Ни в одном из режимов чужой код не исполняется в основном процессе сервера.
"""

from __future__ import annotations

import base64
import io
import json
import shutil
import subprocess
import tarfile
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from backend.app.core.config import get_settings

# Максимальный размер сохраняемого лога песочницы (защита БД и ОЗУ)
MAX_LOG_CHARS = 16_000
SANDBOX_JOBS_QUEUE = "sandbox:jobs"


@dataclass
class VerificationResult:
    """Результат запуска тестов проекта в изолированной Docker-песочнице."""

    sandbox_status: str  # passed | no_tests | failed | timeout | sandbox_unavailable
    exit_code: int
    duration_ms: int
    output_log: str


def pack_directory_to_b64_tar(project_dir: Path) -> str:
    """Упаковывает каталог проекта в tar-архив (base64) для передачи воркеру."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for item in sorted(project_dir.rglob("*")):
            if item.is_file():
                arcname = str(item.relative_to(project_dir)).replace("\\", "/")
                tar.add(item, arcname=arcname)
    return base64.b64encode(buf.getvalue()).decode("ascii")


class SandboxVerifier:
    """Оркестратор одноразового Docker-контейнера для прогона тестов проекта."""

    def build_docker_command(self, copy_dir: Path, container_name: str) -> list[str]:
        """Формирует список аргументов docker run с жёсткими флагами изоляции."""
        settings = get_settings()
        return [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--memory",
            settings.sandbox_memory_limit,
            "--memory-swap",
            settings.sandbox_memory_limit,
            "--cpus",
            settings.sandbox_cpu_limit,
            "--pids-limit",
            "128",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--user",
            "10001:10001",
            "-v",
            f"{copy_dir.resolve()}:/work:rw",
            "-w",
            "/work",
            settings.sandbox_image,
            "pytest",
            "-q",
        ]

    def _run_via_redis_worker(self, project_dir: Path, timeout: int) -> VerificationResult:
        """Отправляет задачу верификации в Redis-очередь внутреннему сервису worker."""
        import redis

        settings = get_settings()
        job_id = uuid.uuid4().hex
        result_key = f"sandbox:result:{job_id}"
        started = time.monotonic()

        payload = {
            "job_id": job_id,
            "result_key": result_key,
            "timeout_seconds": timeout,
            "archive_b64": pack_directory_to_b64_tar(project_dir),
        }

        try:
            client = redis.Redis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=timeout + 25,
            )
            client.rpush(SANDBOX_JOBS_QUEUE, json.dumps(payload))
            raw = client.blpop(result_key, timeout=timeout + 15)
        except Exception as exc:
            duration_ms = int((time.monotonic() - started) * 1000)
            return VerificationResult(
                sandbox_status="sandbox_unavailable",
                exit_code=-1,
                duration_ms=duration_ms,
                output_log=f"Очередь верификации Redis недоступна: {exc}",
            )

        if raw is None:
            duration_ms = int((time.monotonic() - started) * 1000)
            return VerificationResult(
                sandbox_status="timeout",
                exit_code=124,
                duration_ms=duration_ms,
                output_log="Внутренний воркер песочницы не ответил в установленный срок.",
            )

        data = json.loads(raw[1])
        return VerificationResult(
            sandbox_status=str(data.get("sandbox_status", "failed")),
            exit_code=int(data.get("exit_code", -1)),
            duration_ms=int(data.get("duration_ms", 0)),
            output_log=str(data.get("output_log", "")),
        )

    def run_tests(self, project_dir: Path, timeout_seconds: int | None = None) -> VerificationResult:
        """Запускает pytest в изолированной Docker-песочнице (через worker или локально)."""
        settings = get_settings()
        timeout = timeout_seconds or settings.sandbox_timeout_seconds

        if settings.sandbox_use_redis_worker:
            return self._run_via_redis_worker(project_dir=project_dir, timeout=timeout)

        container_name = f"kr-sandbox-{uuid.uuid4().hex[:12]}"

        # Монтируем исключительно временную копию проекта, а не оригинал
        temp_root = Path(tempfile.mkdtemp(prefix="kr_sandbox_"))
        copy_dir = temp_root / "project"
        started = time.monotonic()

        try:
            shutil.copytree(project_dir, copy_dir)
            cmd = self.build_docker_command(copy_dir=copy_dir, container_name=container_name)

            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
            except FileNotFoundError:
                duration_ms = int((time.monotonic() - started) * 1000)
                return VerificationResult(
                    sandbox_status="sandbox_unavailable",
                    exit_code=-1,
                    duration_ms=duration_ms,
                    output_log="Docker CLI не найден на хосте; небезопасное исполнение отменено.",
                )
            except subprocess.TimeoutExpired:
                # Принудительно завершаем зависший контейнер по имени
                subprocess.run(
                    ["docker", "kill", container_name],
                    capture_output=True,
                    check=False,
                )
                duration_ms = int((time.monotonic() - started) * 1000)
                return VerificationResult(
                    sandbox_status="timeout",
                    exit_code=124,
                    duration_ms=duration_ms,
                    output_log=f"Превышен лимит времени выполнения песочницы ({timeout} с).",
                )

            duration_ms = int((time.monotonic() - started) * 1000)
            combined_log = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            if len(combined_log) > MAX_LOG_CHARS:
                combined_log = combined_log[:MAX_LOG_CHARS] + "\n...[вывод усечён]"

            if proc.returncode == 0:
                status_str = "passed"
            elif proc.returncode == 5:
                # Код 5 pytest означает отсутствие тестовых файлов в проекте
                status_str = "no_tests"
                combined_log = (
                    "Предупреждение: в проекте не обнаружены автоматические тесты pytest.\n"
                    + combined_log
                ).strip()
            else:
                status_str = "failed"

            return VerificationResult(
                sandbox_status=status_str,
                exit_code=proc.returncode,
                duration_ms=duration_ms,
                output_log=combined_log,
            )
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)
