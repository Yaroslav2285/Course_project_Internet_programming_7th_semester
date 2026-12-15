"""Автоматические тесты контрольного legacy-проекта для верификации рефакторинга."""

from orders import calculate_discount, create_invoice, process_order_batch, sum_positive_prices
from reporting import LegacyReportManager, sum_positive_items


def test_calculate_discount() -> None:
    assert calculate_discount(200, True, True, True) == 50.0
    assert calculate_discount(200, True, False, True) == 0.0
    assert calculate_discount(50, True, True, True) == 0.0


def test_create_invoice() -> None:
    inv = create_invoice("ORD-1", "Ivan", 100.0, 0.2, 10.0, "RUB")
    assert inv["total"] == 108.0


def test_process_order_batch() -> None:
    assert process_order_batch(100.0, 2) == 264.6


def test_sum_positive_duplicates() -> None:
    assert sum_positive_prices([-5, 2, 3]) == 10
    assert sum_positive_items([-5, 2, 3]) == 10


def test_report_manager() -> None:
    mgr = LegacyReportManager()
    assert mgr.count_records([1, 2, 3]) == 3
    assert mgr.format_currency(12.5) == "12.50 RUB"
