# Минимальный изолированный образ песочницы для запуска тестов загруженного Python-кода.
# Содержит только Python и pytest, запускается от непривилегированного UID 10001.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTEST_ADDOPTS="-o cache_dir=/tmp/.pytest_cache"

RUN pip install --no-cache-dir pytest

RUN groupadd --gid 10001 sandbox \
    && useradd --uid 10001 --gid sandbox --no-create-home sandbox \
    && mkdir -p /work \
    && chown -R sandbox:sandbox /work

WORKDIR /work
USER 10001:10001

CMD ["pytest", "-q"]
