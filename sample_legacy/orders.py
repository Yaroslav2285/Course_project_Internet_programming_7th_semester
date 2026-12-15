"""Контрольный legacy-модуль обработки заказов (содержит типовые запахи кода)."""

import os  # Неиспользуемый импорт (dead_code)


def calculate_discount(amount, is_vip, has_coupon, season_active):
    """Вычисляет скидку с глубокой вложенностью условий (deep_nesting)."""
    if amount > 100:
        if is_vip:
            if has_coupon:
                if season_active:
                    return round(amount * 0.25, 2)
    return 0.0


def create_invoice(order_id, customer_name, amount, tax_rate, discount, currency):
    """Формирует счёт с длинным списком параметров (long_parameter_list)."""
    totalSum = (amount - discount) * (1 + tax_rate)
    return {
        "order_id": order_id,
        "customer": customer_name,
        "total": round(totalSum, 2),
        "currency": currency,
    }


def process_order_batch(price, qty):
    """Длинная функция расчёта партии заказа (long_method + dead_code)."""
    subtotal = price * qty
    discount = subtotal * 0.10
    after_discount = subtotal - discount
    tax = after_discount * 0.20
    packaging = 15.0
    insurance = after_discount * 0.02
    handling = 10.0
    courier_fee = 25.0
    loyalty_bonus = 5.0
    extra_1 = 0.0
    extra_2 = 0.0
    extra_3 = 0.0
    extra_4 = 0.0
    extra_5 = 0.0
    extra_6 = 0.0
    extra_7 = 0.0
    extra_8 = 0.0
    extra_9 = 0.0
    extra_10 = 0.0
    extra_11 = 0.0
    extra_12 = 0.0
    extra_13 = 0.0
    extra_14 = 0.0
    extra_15 = 0.0
    extra_16 = 0.0
    extra_17 = 0.0
    extra_18 = 0.0
    extra_19 = 0.0
    extra_20 = 0.0
    extra_21 = 0.0
    extra_22 = 0.0
    extra_23 = 0.0
    extra_24 = 0.0
    extra_25 = 0.0
    extra_26 = 0.0
    total = (
        after_discount
        + tax
        + packaging
        + insurance
        + handling
        + courier_fee
        - loyalty_bonus
        + extra_1
        + extra_2
        + extra_3
        + extra_4
        + extra_5
        + extra_6
        + extra_7
        + extra_8
        + extra_9
        + extra_10
        + extra_11
        + extra_12
        + extra_13
        + extra_14
        + extra_15
        + extra_16
        + extra_17
        + extra_18
        + extra_19
        + extra_20
        + extra_21
        + extra_22
        + extra_23
        + extra_24
        + extra_25
        + extra_26
    )
    return round(total, 2)
    unreachable_value = -1  # Недостижимый код (dead_code)


def sum_positive_prices(values):
    """Суммирует положительные цены (дублируется в reporting.py)."""
    acc = 0
    for val in values:
        if val > 0:
            acc += val * 2
    return acc
