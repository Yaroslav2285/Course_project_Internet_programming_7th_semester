# Система автоматического рефакторинга legacy-кода с использованием статического анализа и ML

<!-- После публикации на GitHub замените <OWNER>/<REPO> на адрес вашего репозитория -->
![CI](https://github.com/<OWNER>/<REPO>/actions/workflows/ci.yml/badge.svg)

Курсовая работа по дисциплине «Интернет-программирование» (ТулГУ, 09.03.04 «Программная инженерия», профиль «Мобильные и веб-приложения», кафедра «Информационная безопасность»). Выполнил студент гр. 220032-11 Водопьянов Я.К. Тема курсовой работы: Разработка системы автоматического рефакторинга legacy-кода с использованием статического анализа и ML (Вариант 2).

## Назначение
Веб-приложение для статического анализа legacy-проектов на языке Python, выявления и приоритизации запахов кода с помощью моделей машинного обучения, формирования предложений по рефакторингу в формате unified diff и изолированной верификации изменений в Docker-песочнице.

## Структура репозитория
- `/backend` — серверная часть (FastAPI, анализатор, ML-инференс, движок рефакторинга LibCST, песочница, отчёты)
- `/ml` — подготовка данных, обучение и оценка моделей
- `/frontend` — клиентское SPA-приложение (React + TypeScript + Vite + Recharts)
- `/sandbox` — минимальный Docker-образ изолированной песочницы (UID 10001, только Python + pytest)
- `/scripts` — инициализация демо-пользователя (`init_db.py`) и дымовой тест (`smoke_test.py`)
- `/tests` — модульные, интеграционные и e2e-тесты
- `/sample_legacy` — контрольный legacy-проект с автотестами для проверки системы

## Запуск через Docker (рекомендуется)

1. Скопируйте шаблон переменных окружения и задайте свои секреты:
   ```powershell
   copy .env.example .env
   ```
2. Проверьте конфигурацию и поднимите стек (`db`, `redis`, `backend`, `worker`, `frontend`):
   ```powershell
   docker compose config
   docker compose up --build -d
   docker compose ps
   ```
3. Соберите образ изолированной песочницы (одноразовые контейнеры верификации):
   ```powershell
   docker compose --profile sandbox build sandbox
   ```
4. Выполните миграции БД и создайте демонстрационного пользователя:
   ```powershell
   docker compose exec backend alembic -c backend/alembic.ini upgrade head
   docker compose exec backend python scripts/init_db.py
   ```
5. Откройте веб-приложение в браузере: `http://127.0.0.1:8080`
6. Запустите дымовой тест полного стека:
   ```powershell
   python scripts/smoke_test.py
   ```
7. Просмотр логов, обновление и остановка:
   ```powershell
   docker compose logs -f backend worker
   docker compose up --build -d
   docker compose down
   ```

## Воспроизведение ML-модели (локально)
Крупные датасеты и файлы `.joblib` не хранятся в Git. Чтобы обучить модель локально:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --prefer-binary -r ml/requirements.txt
python -m ml.prepare_dataset --use-stdlib
python -m ml.train
```
Модель сохранится в `ml/models/smell_prioritizer.joblib` (метаданные — в `ml/models/model_metadata.json`).
