"""Приведение значений к сравнимому виду (спека: «Сравнение значений»)."""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")


def text(value) -> str | None:
    """Строка без пробелов по краям; пустая строка — отсутствие значения."""
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, datetime):
        value = value.strftime("%Y-%m-%d %H:%M:%S")
    elif isinstance(value, date):
        value = value.isoformat()
    s = str(value).strip()
    return s or None


def upper(value) -> str | None:
    s = text(value)
    return s.upper() if s else None


def parse_datetime(value) -> datetime | None:
    """`YYYY-MM-DD HH:MM:SS` или ячейка-дата Excel."""
    if isinstance(value, datetime):
        return value
    s = text(value)
    if s is None or not _DATETIME.match(s):
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def parse_date(value) -> date | None:
    """`YYYY-MM-DD` или ячейка-дата Excel."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = text(value)
    if s is None or not _DATE.match(s):
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def parse_amount(value) -> Decimal | None:
    """Число, округлённое до 2 знаков половиной вверх; None — не число."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        d = Decimal(str(value))
    else:
        s = text(value)
        if s is None:
            return None
        try:
            d = Decimal(s.replace(",", "."))
        except InvalidOperation:
            return None
    if not d.is_finite():
        return None
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


def is_currency_code(value: str | None) -> bool:
    return value is not None and bool(_CURRENCY.match(value))


def fmt(amount: Decimal | None) -> str:
    return "" if amount is None else f"{amount:.2f}"
