"""Контрольный legacy-модуль отчётности (God Class и дублирование кода)."""


class LegacyReportManager:
    """Большой класс с избыточным числом методов (god_class)."""

    def format_header(self, title):
        return f"=== {title} ==="

    def format_footer(self):
        return "=== END ==="

    def count_records(self, items):
        return len(items)

    def filter_active(self, items):
        return [x for x in items if x]

    def format_currency(self, amount):
        return f"{amount:.2f} RUB"

    def build_summary(self, items):
        return {"count": len(items)}

    def validate_title(self, title):
        return bool(title and title.strip())

    def normalize_code(self, code):
        return code.strip().upper()

    def build_csv_row(self, values):
        return ",".join(str(v) for v in values)

    def build_plain_line(self, key, value):
        return f"{key}: {value}"

    def is_empty(self, items):
        return len(items) == 0


def sum_positive_items(values):
    """Структурный дубликат sum_positive_prices из orders.py (duplicate_code)."""
    acc = 0
    for val in values:
        if val > 0:
            acc += val * 2
    return acc
