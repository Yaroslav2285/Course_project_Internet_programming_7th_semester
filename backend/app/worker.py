"""Внутренний фоновый воркер изолированной верификации в Docker-песочнице.

Работает во внутренней сети internal_net без публикации портов наружу.
Получает задачи из очереди Redis (sandbox:jobs), создаёт временный Docker-том
для одного проекта, запускает одноразовый контейнер kr-sandbox:1.0 со всеми
флагами изоляции и возвращает результат верификации обратно в Redis.
"""

from __future__ import annotations

import base64
import json
import subprocess
import time
import uuid

import redis

from backend.app.core.config import get_settings
from backend.app.services.sandbox import MAX_LOG_CHARS, SANDBOX_JOBS_QUEUE


def execute_sandbox_job(archive_b64: str, timeout_seconds: int) -> dict:
    """Распаковывает проект во временный том и запускает pytest в kr-sandbox:1.0."""
    settings = get_settings()
    job_uid = uuid.uuid4().hex[:12]
    volume_name = f"kr_sb_vol_{job_uid}"
    container_name = f"kr-sandbox-{job_uid}"
    tar_bytes = base64.b64decode(archive_b64)
    started = time.monotonic()

    try:
        # 1. Создаём изолированный временный том только для этой проверки
        subprocess.run(
            ["docker", "volume", "create", volume_name],
            capture_output=True,
            check=True,
        )

        # 2. Загружаем файлы проекта в том от непривилегированного UID 10001
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-i",
                "--network",
                "none",
                "--user",
                "10001:10001",
                "-v",
                f"{volume_name}:/work:rw",
                settings.sandbox_image,
                "python",
                "-c",
                "import sys,tarfile; tarfile.open(fileobj=sys.stdin.buffer,mode='r:gz').extractall('/work')",
            ],
            input=tar_bytes,
            capture_output=True,
            timeout=20,
            check=True,
        )

        # 3. Запускаем тесты в полностью изолированной песочнице
        cmd = [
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
            "-e",
            "PYTHONPATH=/work",
            "-v",
            f"{volume_name}:/work:rw",
            "-w",
            "/work",
            settings.sandbox_image,
            "pytest",
            "-q",
        ]

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", container_name], capture_output=True, check=False)
            return {
                "sandbox_status": "timeout",
                "exit_code": 124,
                "duration_ms": int((time.monotonic() - started) * 1000),
                "output_log": f"Превышен лимит времени выполнения песочницы ({timeout_seconds} с).",
            }

        duration_ms = int((time.monotonic() - started) * 1000)
        combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        if len(combined) > MAX_LOG_CHARS:
            combined = combined[:MAX_LOG_CHARS] + "\n...[вывод усечён]"

        if proc.returncode == 0:
            status_str = "passed"
        elif proc.returncode == 5:
            status_str = "no_tests"
            combined = (
                "Предупреждение: в проекте не обнаружены автоматические тесты pytest.\n"
                + combined
            ).strip()
        else:
            status_str = "failed"

        return {
            "sandbox_status": status_str,
            "exit_code": proc.returncode,
            "duration_ms": duration_ms,
            "output_log": combined,
        }
    except Exception as exc:
        return {
            "sandbox_status": "sandbox_unavailable",
            "exit_code": -1,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "output_log": f"Ошибка запуска песочницы в воркере: {exc}",
        }
    finally:
        # Всегда удаляем временный том после завершения проверки
        subprocess.run(["docker", "volume", "rm", "-f", volume_name], capture_output=True, check=False)


def main() -> None:
    """Основной цикл обработки очереди задач верификации из Redis."""
    settings = get_settings()
    client = redis.Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=15,
    )
    print(f"Sandbox worker запущен (очередь: {SANDBOX_JOBS_QUEUE}, образ: {settings.sandbox_image})")

    while True:
        try:
            item = client.blpop(SANDBOX_JOBS_QUEUE, timeout=5)
        except redis.exceptions.TimeoutError:
            continue
        if item is None:
            continue
        _, raw_payload = item
        job = json.loads(raw_payload)
        result = execute_sandbox_job(
            archive_b64=job["archive_b64"],
            timeout_seconds=int(job.get("timeout_seconds", settings.sandbox_timeout_seconds)),
        )
        result_key = job["result_key"]
        client.rpush(result_key, json.dumps(result, ensure_ascii=False))
        client.expire(result_key, 300)


if __name__ == "__main__":
    main()
