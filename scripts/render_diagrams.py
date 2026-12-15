"""Генератор чётких PNG-диаграмм (Рисунки 1–7 и 10) для вставки в Word-записку.

Использует matplotlib (уже установлен в .venv) и сохраняет изображения в
docs/diagrams/png/ с разрешением 200 DPI для чёткой печати на листе А4.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

OUT_DIR = Path("docs/diagrams/png")


def _box(
    ax: plt.Axes,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str,
    fc: str = "#eff6ff",
    ec: str = "#1d4ed8",
    fontsize: int = 9,
    bold: bool = False,
) -> None:
    """Рисует прямоугольный блок с подписью по центру."""
    rect = mpatches.FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.02,rounding_size=0.02",
        facecolor=fc,
        edgecolor=ec,
        linewidth=1.3,
    )
    ax.add_patch(rect)
    ax.text(
        x + w / 2,
        y + h / 2,
        text,
        ha="center",
        va="center",
        fontsize=fontsize,
        fontweight="bold" if bold else "normal",
        color="#0f172a",
        family="DejaVu Sans",
    )


def _arrow(
    ax: plt.Axes,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    label: str = "",
    lx_off: float = 0.0,
    ly_off: float = 0.02,
) -> None:
    """Рисует направленную стрелку между двумя точками с опциональной подписью."""
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops={"arrowstyle": "->", "color": "#334155", "lw": 1.3},
    )
    if label:
        ax.text(
            (x1 + x2) / 2 + lx_off,
            (y1 + y2) / 2 + ly_off,
            label,
            ha="center",
            va="center",
            fontsize=8,
            color="#334155",
            family="DejaVu Sans",
        )


def _new_canvas(w: float = 10.5, h: float = 5.2) -> tuple[plt.Figure, plt.Axes]:
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    return fig, ax


def render_fig_01() -> None:
    """Рисунок 1 – Сравнение бизнес-процессов рефакторинга «как сейчас» и «как будет»."""
    fig, ax = _new_canvas(11, 5.2)
    ax.text(0.5, 0.94, "Процесс «как сейчас» (ручной рефакторинг)", ha="center", fontsize=10, fontweight="bold")
    asis = ["Получение\nlegacy-кода", "Ручной осмотр\nмодулей", "Субъективный\nпоиск проблем", "Ручные\nправки кода", "Локальный тест\nи код-ревью"]
    for i, lbl in enumerate(asis):
        x = 0.03 + i * 0.195
        _box(ax, x, 0.68, 0.16, 0.18, lbl, fc="#f1f5f9", ec="#64748b", fontsize=8.5)
        if i < len(asis) - 1:
            _arrow(ax, x + 0.16, 0.77, x + 0.195, 0.77)

    ax.text(0.5, 0.52, "Процесс «как будет» (с использованием веб-системы)", ha="center", fontsize=10, fontweight="bold")
    tobe = [
        "Загрузка проекта\n(ZIP / Git URL)",
        "Статический анализ\n(AST + Radon)",
        "ML-ранжирование\nзапахов кода",
        "Генерация diff\n(LibCST) + выбор",
        "Docker-песочница\nи отчёт / откат",
    ]
    for i, lbl in enumerate(tobe):
        x = 0.03 + i * 0.195
        _box(ax, x, 0.24, 0.16, 0.20, lbl, fc="#eff6ff", ec="#2563eb", fontsize=8.5)
        if i < len(tobe) - 1:
            _arrow(ax, x + 0.16, 0.34, x + 0.195, 0.34)

    _box(ax, 0.72, 0.03, 0.25, 0.11, "При сбое тестов:\nавтоматический откат", fc="#fef2f2", ec="#dc2626", fontsize=8)
    _arrow(ax, 0.89, 0.24, 0.85, 0.14)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig_01.png", dpi=200)
    plt.close(fig)


def render_fig_02() -> None:
    """Рисунок 2 – Компонентная архитектура веб-приложения и потоки данных."""
    fig, ax = _new_canvas(11, 6.0)
    _box(ax, 0.04, 0.78, 0.92, 0.18, "Клиент (Браузер — React 19 + TypeScript + Vite + Recharts + DiffViewer)", fc="#ecfeff", ec="#0891b2", fontsize=9.5, bold=True)
    _box(ax, 0.04, 0.38, 0.92, 0.30, "", fc="#f8fafc", ec="#2563eb")
    ax.text(0.5, 0.64, "Серверная часть (Python + FastAPI + Pydantic v2)", ha="center", fontsize=9.5, fontweight="bold", color="#1e3a8a")
    mods = ["Auth\n(JWT/Argon2)", "Upload\n(ZIP/Git)", "Analyzer\n(AST/Radon)", "ML Service\n(sklearn)", "Refactor\n(LibCST)", "Reports\n(JSON/PDF)"]
    for i, m in enumerate(mods):
        _box(ax, 0.06 + i * 0.148, 0.42, 0.132, 0.17, m, fc="#eff6ff", ec="#2563eb", fontsize=8)

    _box(ax, 0.04, 0.06, 0.21, 0.20, "PostgreSQL 16\n(6 таблиц БД)", fc="#f0fdf4", ec="#15803d", fontsize=8.5, bold=True)
    _box(ax, 0.28, 0.06, 0.20, 0.20, "Redis 7\n(очередь задач)", fc="#fff7ed", ec="#ea580c", fontsize=8.5, bold=True)
    _box(ax, 0.51, 0.06, 0.21, 0.20, "Внутренний Worker\n(docker-cli)", fc="#fefce8", ec="#ca8a04", fontsize=8.5, bold=True)
    _box(ax, 0.75, 0.06, 0.21, 0.20, "kr-sandbox:1.0\n(--network none,\nUID 10001)", fc="#fef2f2", ec="#dc2626", fontsize=8, bold=True)

    _arrow(ax, 0.50, 0.78, 0.50, 0.68, "HTTP/JSON + JWT", lx_off=0.11, ly_off=0.0)
    _arrow(ax, 0.15, 0.38, 0.15, 0.26, "SQLAlchemy")
    _arrow(ax, 0.38, 0.38, 0.38, 0.26, "sandbox:jobs")
    _arrow(ax, 0.48, 0.16, 0.51, 0.16)
    _arrow(ax, 0.72, 0.16, 0.75, 0.16)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig_02.png", dpi=200)
    plt.close(fig)


def render_fig_03() -> None:
    """Рисунок 3 – Диаграмма вариантов использования системы."""
    fig, ax = _new_canvas(10.5, 5.6)
    _box(ax, 0.04, 0.42, 0.18, 0.16, "Разработчик /\nПользователь", fc="#fef3c7", ec="#d97706", fontsize=9, bold=True)
    ucs = [
        "Регистрация и вход (JWT)",
        "Загрузка проекта (ZIP / Git URL)",
        "Статический и ML-анализ",
        "Фильтрация находок, просмотр кода и diff",
        "Применение или отклонение патча",
        "Просмотр графиков до/после и истории",
        "Экспорт отчёта (JSON / PDF)",
    ]
    for i, u in enumerate(ucs):
        y = 0.84 - i * 0.13
        _box(ax, 0.32, y, 0.36, 0.095, u, fc="#eff6ff", ec="#2563eb", fontsize=8.5)
        _arrow(ax, 0.22, 0.50, 0.32, y + 0.047)

    _box(ax, 0.74, 0.28, 0.23, 0.14, "Верификация в\nDocker-песочнице\nи откат при сбое", fc="#fef2f2", ec="#dc2626", fontsize=8.5)
    _arrow(ax, 0.68, 0.367, 0.74, 0.35, "<<include>>", ly_off=0.03)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig_03.png", dpi=200)
    plt.close(fig)


def render_fig_04() -> None:
    """Рисунок 4 – Диаграмма последовательности основного сценария работы."""
    fig, ax = _new_canvas(11, 5.8)
    actors = ["Пользователь", "Frontend\n(React)", "Backend\n(FastAPI)", "Анализатор\n+ ML + LibCST", "Worker +\nkr-sandbox", "PostgreSQL"]
    xs = [0.08 + i * 0.168 for i in range(len(actors))]
    for x, name in zip(xs, actors, strict=True):
        _box(ax, x - 0.068, 0.86, 0.136, 0.10, name, fc="#eff6ff", ec="#1d4ed8", fontsize=8, bold=True)
        ax.plot([x, x], [0.05, 0.86], linestyle="--", color="#94a3b8", lw=1)

    steps = [
        (0, 1, 0.78, "1. Загрузка ZIP / Git"),
        (1, 2, 0.71, "2. POST /projects/upload"),
        (2, 5, 0.64, "3. Сохранение Project"),
        (1, 2, 0.55, "4. POST /projects/{id}/analyze"),
        (2, 3, 0.48, "5. AST, метрики, ML, LibCST diff"),
        (2, 5, 0.41, "6. Запись Run, Findings, Patches"),
        (0, 1, 0.32, "7. Просмотр diff -> «Применить»"),
        (1, 2, 0.25, "8. POST /patches/{id}/apply"),
        (2, 4, 0.18, "9. Redis -> pytest в kr-sandbox:1.0"),
        (4, 2, 0.10, "10. passed -> applied | failed -> откат"),
    ]
    for a, b, y, lbl in steps:
        _arrow(ax, xs[a], y, xs[b], y, lbl, ly_off=0.025)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig_04.png", dpi=200)
    plt.close(fig)


def render_fig_05() -> None:
    """Рисунок 5 – Диаграмма модулей и классов серверной части."""
    fig, ax = _new_canvas(11, 5.6)
    classes = [
        (0.03, 0.64, 0.28, 0.28, "AuthService\n──────────\n+ register()\n+ authenticate()\n+ verify_token()"),
        (0.36, 0.64, 0.28, 0.28, "ProjectUploadService\n──────────\n+ save_uploaded_zip()\n+ clone_public_git_repo()\n- validate_zip_security()"),
        (0.69, 0.64, 0.28, 0.28, "ReportService\n──────────\n+ build_json_report()\n+ build_pdf_report()"),
        (0.03, 0.12, 0.28, 0.34, "StaticAnalyzerService\n──────────\n+ analyze_project()\n+ analyze_source()\n+ detect_6_smells()\n+ compute_11_features()"),
        (0.36, 0.12, 0.28, 0.34, "RefactoringEngine\n──────────\n+ propose_patch()\n+ remove_dead_code()\n+ guard_clauses()\n+ rename_pep8 / extract()"),
        (0.69, 0.32, 0.28, 0.22, "SmellPrioritizer (ML)\n──────────\n+ load_model()\n+ predict_one()"),
        (0.69, 0.06, 0.28, 0.21, "SandboxVerifier + Worker\n──────────\n+ run_tests()\n+ execute_sandbox_job()"),
    ]
    for x, y, w, h, txt in classes:
        _box(ax, x, y, w, h, txt, fc="#f8fafc", ec="#1e40af", fontsize=8)
    _arrow(ax, 0.31, 0.29, 0.36, 0.29)
    _arrow(ax, 0.64, 0.38, 0.69, 0.42)
    _arrow(ax, 0.64, 0.20, 0.69, 0.17)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig_05.png", dpi=200)
    plt.close(fig)


def render_fig_06() -> None:
    """Рисунок 6 – ER-диаграмма базы данных системы."""
    fig, ax = _new_canvas(11, 5.8)
    tables = [
        (0.03, 0.58, 0.27, 0.34, "USERS\n──────────\nPK id (UUID)\nUK email\npassword_hash\ncreated_at"),
        (0.37, 0.58, 0.27, 0.34, "PROJECTS\n──────────\nPK id (UUID)\nFK owner_id\nname, source_type\nsource_url, storage_path"),
        (0.71, 0.58, 0.27, 0.34, "ANALYSIS_RUNS\n──────────\nPK id (UUID)\nFK project_id\nstatus, model_version\nmetrics_before/after"),
        (0.03, 0.08, 0.28, 0.36, "CODE_FINDINGS\n──────────\nPK id (UUID)\nFK run_id\nfile_path, symbol_name\nsmell_type, ml_score\npriority, feature_vector"),
        (0.37, 0.08, 0.27, 0.36, "REFACTORING_PATCHES\n──────────\nPK id (UUID)\nFK/UK finding_id\nrefactoring_type\nunified_diff, status"),
        (0.71, 0.08, 0.27, 0.36, "VERIFICATION_LOGS\n──────────\nPK id (UUID)\nFK patch_id\nsandbox_status\nexit_code, duration_ms\noutput_log"),
    ]
    for x, y, w, h, txt in tables:
        _box(ax, x, y, w, h, txt, fc="#f0fdf4", ec="#15803d", fontsize=8)
    _arrow(ax, 0.30, 0.75, 0.37, 0.75, "1 : N")
    _arrow(ax, 0.64, 0.75, 0.71, 0.75, "1 : N")
    _arrow(ax, 0.84, 0.58, 0.17, 0.44, "1 : N", ly_off=0.03)
    _arrow(ax, 0.31, 0.26, 0.37, 0.26, "1 : 0..1")
    _arrow(ax, 0.64, 0.26, 0.71, 0.26, "1 : N")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig_06.png", dpi=200)
    plt.close(fig)


def render_fig_07() -> None:
    """Рисунок 7 – Схема алгоритма анализа, рефакторинга и верификации."""
    fig, ax = _new_canvas(10.5, 6.2)
    nodes = [
        (0.30, 0.88, 0.40, 0.08, "Начало: входной Python-проект (ZIP / Git)", "#dcfce7", "#15803d"),
        (0.25, 0.74, 0.50, 0.09, "1. Валидация файлов и разбор AST (пропуск SyntaxError)", "#eff6ff", "#2563eb"),
        (0.25, 0.60, 0.50, 0.09, "2. Расчёт 11 метрик, поиск 6 запахов + ML-приоритизация", "#eff6ff", "#2563eb"),
        (0.25, 0.46, 0.50, 0.09, "3. Генерация unified diff через LibCST (4 преобразования)", "#eff6ff", "#2563eb"),
        (0.25, 0.32, 0.50, 0.09, "4. Подтверждение пользователем -> бэкап -> ast.parse", "#fef3c7", "#d97706"),
        (0.25, 0.18, 0.50, 0.09, "5. Верификация pytest в Docker-песочнице kr-sandbox:1.0", "#fef2f2", "#dc2626"),
        (0.05, 0.03, 0.40, 0.09, "Тесты пройдены -> статус applied,\nпересчёт metrics_after", "#dcfce7", "#15803d"),
        (0.55, 0.03, 0.40, 0.09, "Сбой / таймаут -> откат из бэкапа,\nстатус rolled_back", "#fee2e2", "#dc2626"),
    ]
    for x, y, w, h, txt, fc, ec in nodes:
        _box(ax, x, y, w, h, txt, fc=fc, ec=ec, fontsize=8.5)
    for y_top, y_bot in [(0.88, 0.83), (0.74, 0.69), (0.60, 0.55), (0.46, 0.41), (0.32, 0.27)]:
        _arrow(ax, 0.50, y_top, 0.50, y_bot)
    _arrow(ax, 0.40, 0.18, 0.25, 0.12, "exit 0 / 5", lx_off=-0.06)
    _arrow(ax, 0.60, 0.18, 0.75, 0.12, "ошибка", lx_off=0.06)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig_07.png", dpi=200)
    plt.close(fig)


def render_fig_10() -> None:
    """Рисунок 10 – Схема развёртывания веб-приложения в контейнерах Docker."""
    fig, ax = _new_canvas(11, 5.6)
    _box(ax, 0.03, 0.42, 0.14, 0.16, "Браузер\nпользователя", fc="#fef3c7", ec="#d97706", fontsize=8.5, bold=True)

    _box(ax, 0.22, 0.56, 0.74, 0.36, "", fc="#f0f9ff", ec="#0284c7")
    ax.text(0.59, 0.88, "Сеть edge_net (внешняя точка входа :8080)", ha="center", fontsize=9, fontweight="bold", color="#0369a1")
    _box(ax, 0.25, 0.61, 0.29, 0.22, "frontend\nnginx:1.27-alpine (non-root)\nпорт 8080:8080", fc="#ffffff", ec="#0284c7", fontsize=8)
    _box(ax, 0.61, 0.61, 0.32, 0.22, "backend (FastAPI, UID 10001)\nбез docker.sock\nтом projects_data", fc="#ffffff", ec="#2563eb", fontsize=8)

    _box(ax, 0.22, 0.06, 0.74, 0.42, "", fc="#f8fafc", ec="#475569")
    ax.text(0.59, 0.44, "Изолированная внутренняя сеть internal_net (порты наружу НЕ открыты)", ha="center", fontsize=9, fontweight="bold", color="#334155")
    _box(ax, 0.25, 0.12, 0.20, 0.25, "db\npostgres:16-alpine\nтом postgres_data", fc="#f0fdf4", ec="#15803d", fontsize=8)
    _box(ax, 0.48, 0.12, 0.18, 0.25, "redis\nredis:7-alpine\nочередь jobs", fc="#fff7ed", ec="#ea580c", fontsize=8)
    _box(ax, 0.69, 0.12, 0.24, 0.25, "worker + kr-sandbox:1.0\ndocker.sock ТОЛЬКО здесь\n--network none, --read-only", fc="#fef2f2", ec="#dc2626", fontsize=7.8)

    _arrow(ax, 0.17, 0.50, 0.25, 0.72, ":8080", lx_off=-0.03)
    _arrow(ax, 0.54, 0.72, 0.61, 0.72, "/api/*")
    _arrow(ax, 0.68, 0.61, 0.35, 0.37)
    _arrow(ax, 0.74, 0.61, 0.57, 0.37)
    _arrow(ax, 0.66, 0.24, 0.69, 0.24)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig_10.png", dpi=200)
    plt.close(fig)


def main() -> None:
    """Генерирует все 8 PNG-диаграмм в docs/diagrams/png/."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    render_fig_01()
    render_fig_02()
    render_fig_03()
    render_fig_04()
    render_fig_05()
    render_fig_06()
    render_fig_07()
    render_fig_10()
    print(f"Все 8 диаграмм сохранены в {OUT_DIR}")


if __name__ == "__main__":
    main()
