"""Заявка на диспут (спека: «Входные данные: файл заявок»)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from . import parsing as p
from .rows import RawRow, RefKind, TxnRef, references

COLUMNS = (
    "complaint_id", "received_time_utc", "transaction_id", "acquirer_reference",
    "purchase_date_utc", "merchant_name", "card_token", "disputed_amount",
    "currency", "reason", "notes",
)
REQUIRED_PARSERS = {
    "complaint_id": p.required_text,
    "received_time_utc": p.timestamp,
    "purchase_date_utc": p.day,
    "merchant_name": p.required_text,
    "card_token": p.required_text,
    "disputed_amount": p.positive_amount,
    "currency": p.currency,
    "reason": p.required_text,   # неизвестное значение — не ошибка формата, а UNKNOWN_REASON на этапе 5
}
REQUIRED_COLUMNS = tuple(REQUIRED_PARSERS)


class ComplaintReason(StrEnum):
    UNRECOGNIZED_TRANSACTION = "UNRECOGNIZED_TRANSACTION"
    FRAUD_SUSPECTED = "FRAUD_SUSPECTED"
    WITHDRAWN = "WITHDRAWN"


@dataclass(frozen=True)
class ValidComplaint:
    """Заявка, у которой все обязательные поля заполнены и в формате."""
    source: RawRow
    complaint_id: str
    received: datetime
    refs: tuple[TxnRef, ...]
    purchase_date: date
    merchant: str
    card: str
    amount: Decimal
    currency: str
    reason: str

    def comparable(self) -> Mapping[str, object]:
        """Поля для проверки согласованности с транзакцией (только заполненные)."""
        fields = {"card_token": self.card, "merchant_name": self.merchant,
                  "purchase_date_utc": self.purchase_date, "currency": self.currency}
        fields |= {ref.kind.value: ref.value for ref in self.refs if ref.kind is RefKind.ARN}
        return fields


@dataclass(frozen=True)
class InvalidComplaint:
    source: RawRow
    refs: tuple[TxnRef, ...]
    invalid_columns: tuple[str, ...]


def parse_complaint(row: RawRow) -> ValidComplaint | InvalidComplaint:
    parsed, errors = p.parse_fields(row.values, REQUIRED_PARSERS)
    errors += p.finer_than_currency(parsed, ("disputed_amount",))
    refs = references(row.values)
    if errors:
        return InvalidComplaint(row, refs, errors)
    return ValidComplaint(
        source=row, refs=refs,
        complaint_id=parsed["complaint_id"], received=parsed["received_time_utc"],
        purchase_date=parsed["purchase_date_utc"], merchant=parsed["merchant_name"],
        card=parsed["card_token"], amount=parsed["disputed_amount"],
        currency=parsed["currency"], reason=parsed["reason"],
    )


def complaint_id_of(row: RawRow) -> str:
    return p.optional_text(row.values.get("complaint_id"))


def fingerprint(row: RawRow) -> Mapping[str, str]:
    """Нормализованные значения всех колонок — для сравнения копий."""
    out = {col: p.optional_text(row.values.get(col)) for col in COLUMNS}
    out["disputed_amount"] = p.comparable_amount(row.values.get("disputed_amount"))
    out["currency"] = out["currency"].upper()
    return out
