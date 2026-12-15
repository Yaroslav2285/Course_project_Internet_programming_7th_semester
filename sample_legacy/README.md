# Контрольный legacy-проект (sample_legacy)

Учебный Python-проект для демонстрации и комплексного тестирования системы автоматического рефакторинга во всех режимах работы.

Заложенные запахи кода (все 6 типов):
1. `dead_code` — неиспользуемый `import os` и недостижимый код в `orders.py`.
2. `deep_nesting` — 4 уровня вложенности в `orders.py:calculate_discount`.
3. `long_parameter_list` — 6 параметров в `orders.py:create_invoice` (+ локальная `camelCase` переменная `totalSum`).
4. `long_method` — длинная функция `orders.py:process_order_batch`.
5. `god_class` — класс `reporting.py:LegacyReportManager` (11 методов).
6. `duplicate_code` — структурное совпадение `orders.py:sum_positive_prices` и `reporting.py:sum_positive_items`.

Автотесты контрольного примера находятся в `tests/test_orders.py` и используются для проверки сохранения поведения после рефакторинга.
