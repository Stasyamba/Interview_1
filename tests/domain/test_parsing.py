"""Модуль domain/parsing.py.

Спека: «Сравнение значений» и форматы колонок во «Входные данные».
"""
from datetime import date, datetime
from decimal import Decimal

import pytest

from dispute.domain import parsing


class TestText:
    """«У всех строк обрезаются пробелы по краям. Пустая строка считается отсутствием значения.»"""

    def test_spaces_around_are_trimmed(self):
        # Дано / Когда: значение с пробелами по краям
        value = parsing.required_text("  CARD-1 ")

        # Тогда: пробелы обрезаны
        assert value == "CARD-1"

    @pytest.mark.parametrize("cell", [None, "", "   "], ids=["пустая ячейка", "пустая строка", "только пробелы"])
    def test_blank_value_means_no_value(self, cell):
        # Дано: пустое значение
        # Когда / Тогда: необязательное поле — пустая строка, обязательное — ошибка формата
        assert parsing.optional_text(cell) == ""
        with pytest.raises(parsing.InvalidValue):
            parsing.required_text(cell)

    def test_whole_number_cell_reads_without_fraction(self):
        # Дано: Excel отдаёт числовой ID как 12345.0
        # Когда / Тогда: читаем как "12345"
        assert parsing.required_text(12345.0) == "12345"


class TestAmount:
    """«Суммы округляются до 2 знаков (половина вверх) и сравниваются точно.»"""

    @pytest.mark.parametrize("cell, expected", [
        (1.005, "1.01"), (2.675, "2.68"), (100, "100.00"), ("42,5", "42.50"),
    ], ids=["1.005 → 1.01", "2.675 → 2.68", "целое → 100.00", "запятая → 42.50"])
    def test_rounded_half_up_to_two_places(self, cell, expected):
        # Дано / Когда: разбираем сумму
        # Тогда: два знака, половина вверх
        assert parsing.amount(cell) == Decimal(expected)

    @pytest.mark.parametrize("cell", [0, -1, "abc", True], ids=["ноль", "минус", "не число", "логическое"])
    def test_disputed_amount_must_be_positive_number(self, cell):
        # Дано / Когда: «число > 0»
        # Тогда: всё остальное — ошибка формата
        with pytest.raises(parsing.InvalidValue):
            parsing.positive_amount(cell)

    def test_refunds_and_chargebacks_empty_means_zero(self):
        """refunded_amount / charged_back_amount: «число ≥ 0; пусто = 0»"""
        # Дано / Когда / Тогда: пусто → 0, отрицательное → ошибка
        assert parsing.covered_amount(None) == Decimal("0.00")
        with pytest.raises(parsing.InvalidValue):
            parsing.covered_amount(-1)


class TestDates:
    """«дата-время YYYY-MM-DD HH:MM:SS, UTC», «дата YYYY-MM-DD»; ячейки-даты Excel тоже принимаются."""

    def test_timestamp_from_text_and_from_excel_date_cell(self):
        # Дано: одно и то же время строкой и ячейкой-датой
        # Когда / Тогда: результат одинаковый
        assert parsing.timestamp("2026-10-01 10:00:00") == parsing.timestamp(datetime(2026, 10, 1, 10))

    def test_payment_date_is_the_date_of_transaction_time(self):
        """«Дата платежа = дата из этого поля»"""
        # Дано / Когда: время транзакции в последнюю секунду суток
        # Тогда: дата — тот же день
        assert parsing.day_of_timestamp("2026-10-01 23:59:59") == date(2026, 10, 1)

    @pytest.mark.parametrize("cell", ["2026-10-01", "2026-02-30 10:00:00", "01.10.2026 10:00:00"],
                             ids=["без времени", "несуществующий день", "чужой формат"])
    def test_timestamp_in_wrong_format(self, cell):
        # Дано / Когда / Тогда: ошибка формата
        with pytest.raises(parsing.InvalidValue):
            parsing.timestamp(cell)


class TestCurrency:
    def test_currency_is_upper_cased(self):
        """«currency приводится к верхнему регистру»"""
        # Дано / Когда / Тогда
        assert parsing.currency(" eur ") == "EUR"

    @pytest.mark.parametrize("cell", ["EURO", "E1", "", None], ids=["4 буквы", "цифра", "пусто", "нет значения"])
    def test_currency_must_be_three_letters(self, cell):
        # Дано / Когда / Тогда: «код ISO 4217 из 3 букв», иначе ошибка формата
        with pytest.raises(parsing.InvalidValue):
            parsing.currency(cell)
