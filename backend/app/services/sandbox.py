"""Сервис изолированной верификации рефакторинга в Docker-песочнице.

Запускает тесты (pytest) загруженного проекта исключительно в одноразовом
Docker-контейнере без сети, с read-only корневой ФС, сбросом всех capabilities,
лимитами CPU/RAM/PID/времени и от непривилегированного пользователя (UID 10001).
Никогда не исполняет пользовательский код в основном процессе сервера.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from backend.app.core.config import get_settings

# Максимальный размер сохраняемого лога песочницы (защита БД и ОЗУ)
MAX_LOG_CHARS = 16_000


@dataclass
class VerificationResult:
    """Результат запуска тестов проекта в изолированной Docker-песочнице."""

    sandbox_status: str  # passed | no_tests | failed | timeout | sandbox_unavailable
    exit_code: int
    duration_ms: int
    output_log: str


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

    def run_tests(self, project_dir: Path, timeout_seconds: int | None = None) -> VerificationResult:
        """Копирует проект во временную папку и запускает pytest в Docker-песочнице."""
        settings = get_settings()
        timeout = timeout_seconds or settings.sandbox_timeout_seconds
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
