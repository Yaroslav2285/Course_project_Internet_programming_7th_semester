"""Скрипт инициализации БД: создание демонстрационного пользователя после миграций.

Запускается вручную или отдельной командой в контейнере backend:
    docker compose exec backend python scripts/init_db.py
"""

from __future__ import annotations

import os

from backend.app.core.security import hash_password
from backend.app.db.models import User
from backend.app.db.session import SessionLocal


def main() -> None:
    """Создаёт тестового пользователя, если он ещё не существует."""
    demo_email = os.getenv("DEMO_USER_EMAIL", "demo@tulsu.ru").lower().strip()
    demo_password = os.getenv("DEMO_USER_PASSWORD", "DemoPass123!")

    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == demo_email).first()
        if existing is not None:
            print(f"Пользователь уже существует: {demo_email}")
            return

        user = User(email=demo_email, password_hash=hash_password(demo_password))
        db.add(user)
        db.commit()
        print(f"Создан демонстрационный пользователь: {demo_email}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
