"""domain/parsing.py — спека: «Сравнение значений» и форматы колонок во «Входных данных»."""
from datetime import date, datetime
from decimal import Decimal

import pytest

from dispute.domain import parsing as p


class TestText:
    def test_spaces_are_trimmed(self):
        assert p.required_text("  CARD-1 ") == "CARD-1"

    @pytest.mark.parametrize("value", [None, "", "   "], ids=["None", "пусто", "пробелы"])
    def test_empty_string_is_absence_of_value(self, value):
        assert p.optional_text(value) == ""
        with pytest.raises(p.InvalidValue):
            p.required_text(value)

    def test_integral_number_cell_reads_without_fraction(self):
        assert p.required_text(12345.0) == "12345"


class TestAmount:
    """«Суммы округляются до 2 знаков (половина вверх) и сравниваются точно.»"""

    @pytest.mark.parametrize("value, expected", [
        (1.005, "1.01"), (2.675, "2.68"), (100, "100.00"), ("42,5", "42.50"),
    ], ids=lambda v: str(v))
    def test_rounded_half_up_to_two_places(self, value, expected):
        assert p.amount(value) == Decimal(expected)

    @pytest.mark.parametrize("value", [0, -1, "abc", True], ids=lambda v: repr(v))
    def test_positive_amount_rejects_non_positive_and_non_numbers(self, value):
        with pytest.raises(p.InvalidValue):
            p.positive_amount(value)

    def test_covered_amount_empty_is_zero(self):
        """refunded_amount / charged_back_amount: «число ≥ 0; пусто = 0»"""
        assert p.covered_amount(None) == Decimal("0.00")
        with pytest.raises(p.InvalidValue):
            p.covered_amount(-1)


class TestDates:
    """«дата-время YYYY-MM-DD HH:MM:SS, UTC» / «дата YYYY-MM-DD»; ячейки-даты Excel тоже принимаются."""

    def test_timestamp_from_string_and_excel_cell(self):
        assert p.timestamp("2026-10-01 10:00:00") == datetime(2026, 10, 1, 10)
        assert p.timestamp(datetime(2026, 10, 1, 10)) == datetime(2026, 10, 1, 10)

    def test_payment_date_is_date_of_transaction_time(self):
        assert p.day_of_timestamp("2026-10-01 23:59:59") == date(2026, 10, 1)

    @pytest.mark.parametrize("value", ["2026-10-01", "2026-02-30 10:00:00", "01.10.2026 10:00:00"])
    def test_wrong_timestamp_format(self, value):
        with pytest.raises(p.InvalidValue):
            p.timestamp(value)


class TestCurrency:
    def test_upper_cased_iso_code(self):
        """«currency приводится к верхнему регистру»"""
        assert p.currency(" eur ") == "EUR"

    @pytest.mark.parametrize("value", ["EURO", "E1", "", None], ids=repr)
    def test_not_three_letters(self, value):
        with pytest.raises(p.InvalidValue):
            p.currency(value)
