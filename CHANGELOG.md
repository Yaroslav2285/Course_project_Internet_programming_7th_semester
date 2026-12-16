# Changelog

История разработки веб-приложения «Система автоматического рефакторинга legacy-кода с использованием статического анализа и ML».

## [v1.0.0] — Релизная версия
- Финализированы серверная часть, клиентское SPA-приложение, модуль машинного обучения, Docker-инфраструктура и CI-конвейер.

## [CI & Testing] — Тестирование, отладка и контрольный проект
- Настроен CI GitHub Actions (`.github/workflows/ci.yml`): backend Ruff + pytest + coverage, `sample_legacy/tests` и сборка Frontend.
- Создан контрольный legacy-проект `/sample_legacy` (все 6 запахов кода + 5 тестов `pytest`).
- Добавлены негативные и security-тесты (`zip-bomb`, symlink, path traversal, SSRF, IDOR, rate limiting, таймаут песочницы) и тест последовательного применения патчей к одному файлу: 33/33 тестов, покрытие `backend/app` — 91 %.

## [Docker & Sandbox] — Контейнеризация и внутренний воркер песочницы
- Созданы multi-stage non-root образы `backend/Dockerfile`, `frontend/Dockerfile` + `nginx.conf`, `sandbox/Dockerfile`, `backend/Dockerfile.worker` и `docker-compose.yml` (`db`, `redis`, `backend`, `worker`, `frontend`).
- Разделены сети `edge_net` и изолированная `internal_net` (без публикации портов БД, Redis и воркера наружу).
- Добавлен сквозной дымовой тест `scripts/smoke_test.py` и подтверждена работа изолированной песочницы `kr-sandbox:1.0` (`--network none`, `--read-only`, UID 10001).

## [Frontend] — Клиентское SPA-приложение
- Реализован интерфейс на React 19 + TypeScript + Vite + Recharts: авторизация, загрузка проектов (ZIP / Git URL), дашборд находок с фильтрами, безопасный просмотр кода с нумерацией строк и unified diff, подтверждение/отклонение патчей, повторный анализ, графики метрик до/после и экспорт отчётов JSON/PDF.

## [Backend] — Серверная часть (FastAPI)
- Реализованы модули: БД PostgreSQL + SQLAlchemy 2.x + миграции Alembic, аутентификация Argon2id/JWT + rate limiting, безопасная загрузка ZIP/Git, статический анализатор AST/Radon (6 запахов кода), ML-инференс, движок рефакторинга LibCST (4 преобразования с перегенерацией diff при последовательных правках), оркестратор Docker-песочницы с откатом и экспорт отчётов JSON/PDF.

## [ML] — Модуль машинного обучения
- Реализованы сбор выборки (`ml/prepare_dataset.py`), групповое обучение без утечки данных (`GroupShuffleSplit` + `GroupKFold`, `random_state=42`, `ml/train.py`) и сервис инференса (`ml/inference.py`). Лучшая модель `HistGradientBoosting` (CV F1 = 0,9917, test F1 = 0,9938).
