"""Разбор сырых значений (спека: «Сравнение значений»).

Парсер возвращает значение нужного типа или бросает InvalidValue — «пустого» результата нет.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Excel хранит числа как float: 0.1 + 0.2 приходит как 0.30000000000000004.
# Сначала округляем до 5 знаков, потом проверяем точность по валюте.
NOISE_PLACES = Decimal("0.00001")
ZERO = Decimal("0.00")
_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")


class InvalidValue(ValueError):
    """Значение пустое там, где обязательно, или не в формате."""


def parse_fields(values: Mapping, parsers: Mapping[str, Callable]) -> tuple[dict, tuple[str, ...]]:
    """Разбирает колонки; возвращает (разобранные значения, колонки с ошибкой)."""
    parsed, errors = {}, []
    for column, parse in parsers.items():
        try:
            parsed[column] = parse(values.get(column))
        except InvalidValue:
            errors.append(column)
    return parsed, tuple(errors)


# строки ----------------------------------------------------------------------

def optional_text(value) -> str:
    """Строка без пробелов по краям; отсутствие значения — пустая строка."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, datetime):
        value = value.strftime("%Y-%m-%d %H:%M:%S")
    elif isinstance(value, date):
        value = value.isoformat()
    return str(value).strip()


def required_text(value) -> str:
    s = optional_text(value)
    if not s:
        raise InvalidValue("empty")
    return s


def currency(value) -> str:
    s = optional_text(value).upper()
    if not _CURRENCY.match(s):
        raise InvalidValue(s)
    return s


def one_of(allowed: set[str]) -> Callable[[object], str]:
    def parse(value) -> str:
        s = optional_text(value).upper()
        if s not in allowed:
            raise InvalidValue(s)
        return s
    return parse


# даты ------------------------------------------------------------------------

def timestamp(value) -> datetime:
    """`YYYY-MM-DD HH:MM:SS` или ячейка-дата Excel."""
    if isinstance(value, datetime):
        return value
    return _strptime(value, _DATETIME, "%Y-%m-%d %H:%M:%S")


def day(value) -> date:
    """`YYYY-MM-DD` или ячейка-дата Excel."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return _strptime(value, _DATE, "%Y-%m-%d").date()


def day_of_timestamp(value) -> date:
    return timestamp(value).date()


def _strptime(value, pattern: re.Pattern, fmt: str) -> datetime:
    s = optional_text(value)
    if not pattern.match(s):
        raise InvalidValue(s)
    try:
        return datetime.strptime(s, fmt)
    except ValueError as e:
        raise InvalidValue(s) from e


# суммы -----------------------------------------------------------------------

def amount(value) -> Decimal:
    """Число, округлённое до 5 знаков половиной вверх; точность по валюте проверяет finer_than_currency."""
    if isinstance(value, bool):
        raise InvalidValue(value)
    if isinstance(value, (int, float, Decimal)):
        d = Decimal(str(value))
    else:
        try:
            d = Decimal(required_text(value).replace(",", "."))
        except InvalidOperation as e:
            raise InvalidValue(value) from e
    if not d.is_finite():
        raise InvalidValue(value)
    return d.quantize(NOISE_PLACES, rounding=ROUND_HALF_UP)


def positive_amount(value) -> Decimal:
    a = amount(value)
    if a <= 0:
        raise InvalidValue(value)
    return a


def covered_amount(value) -> Decimal:
    """Возвраты / чарджбэки: пусто = 0, иначе число ≥ 0."""
    if not optional_text(value):
        return ZERO
    a = amount(value)
    if a < 0:
        raise InvalidValue(value)
    return a


def comparable_amount(value) -> str:
    """Сумма как строка для сравнения копий; неразборчивое значение — как есть."""
    try:
        return f"{amount(value).normalize():f}"
    except InvalidValue:
        return optional_text(value)


# точность суммы по валюте ------------------------------------------------------

# Знаков после запятой у валюты по ISO 4217; валюты не из списка — 2
MINOR_UNITS = {
    **dict.fromkeys(("BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG", "RWF",
                     "UGX", "UYI", "VND", "VUV", "XAF", "XOF", "XPF"), 0),
    **dict.fromkeys(("BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"), 3),
    "CLF": 4, "UYW": 4,
}
DEFAULT_MINOR_UNITS = 2


def minor_units(currency_code: str) -> int:
    return MINOR_UNITS.get(currency_code, DEFAULT_MINOR_UNITS)


def finer_than_currency(parsed: Mapping, amount_columns: tuple[str, ...], currency_column: str = "currency") -> tuple[str, ...]:
    """Колонки сумм, в которых знаков после запятой больше, чем у валюты строки."""
    if currency_column not in parsed:
        return ()
    places = minor_units(parsed[currency_column])
    return tuple(c for c in amount_columns if c in parsed and _decimal_places(parsed[c]) > places)


def _decimal_places(d: Decimal) -> int:
    return max(0, -d.normalize().as_tuple().exponent)


def fmt(value) -> str:
    return f"{value:.2f}" if isinstance(value, Decimal) else str(value)
