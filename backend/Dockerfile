# Multi-stage Dockerfile для серверной части (FastAPI + статический анализатор + ML)
# Сборка выполняется из корня репозитория (context: .), чтобы включить пакеты backend и ml.

FROM python:3.12-slim AS builder

WORKDIR /build

# Системные зависимости для сборки колёс при необходимости
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Сначала копируем только зависимости для эффективного кеширования слоёв Docker
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# Финальный минимальный runtime-образ
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# git нужен для импорта публичных HTTPS-репозиториев; удаляем списки apt
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    && rm -rf /var/lib/apt/lists/*

# Копируем установленные Python-пакеты из builder-стадии
COPY --from=builder /install /usr/local

# Создаём непривилегированного пользователя (не запускаем сервис от root)
RUN groupadd --gid 10001 appgroup \
    && useradd --uid 10001 --gid appgroup --create-home appuser \
    && mkdir -p /app/storage/projects \
    && chown -R appuser:appgroup /app

COPY --chown=appuser:appgroup backend ./backend
COPY --chown=appuser:appgroup ml ./ml
COPY --chown=appuser:appgroup scripts ./scripts

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
