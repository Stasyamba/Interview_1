"""Транзакция PSP (спека: «Входные данные: файл транзакций»).

Строка с ошибкой формата остаётся в поиске (по ID, ARN, как кандидат), но становится
CorruptTransaction: её нельзя точно сопоставить по атрибутам, и на этапе 5 она даёт TXN_DATA_INCONSISTENT.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from . import parsing as p
from .rows import RawRow, RefKind, TxnRef, references


class TxnStatus(StrEnum):
    SETTLED = "SETTLED"
    REFUNDED = "REFUNDED"
    PENDING = "PENDING"
    DECLINED = "DECLINED"


COLUMNS = (
    "transaction_id", "merchant_order_id", "acquirer_reference", "transaction_time_utc",
    "merchant_name", "card_token", "card_scheme", "amount", "currency", "status",
    "refunded_amount", "charged_back_amount",
)
PARSERS = {
    "transaction_id": p.required_text,
    "transaction_time_utc": p.day_of_timestamp,
    "merchant_name": p.required_text,
    "card_token": p.required_text,
    "card_scheme": p.one_of({"VISA", "MASTERCARD"}),
    "amount": p.positive_amount,
    "currency": p.currency,
    "status": p.one_of(set(TxnStatus)),
    "refunded_amount": p.covered_amount,
    "charged_back_amount": p.covered_amount,
}
REQUIRED_COLUMNS = tuple(c for c in PARSERS if c not in ("refunded_amount", "charged_back_amount"))
AMOUNT_COLUMNS = ("amount", "refunded_amount", "charged_back_amount")

# колонка → поле для проверки согласованности с заявкой
_COMPARABLE = {"card_token": "card_token", "merchant_name": "merchant_name",
               "transaction_time_utc": "purchase_date_utc", "currency": "currency"}


@dataclass(frozen=True)
class ValidTransaction:
    source: RawRow
    id: str
    refs: tuple[TxnRef, ...]
    date: date
    merchant: str
    card: str
    card_scheme: str
    amount: Decimal
    currency: str
    status: TxnStatus
    refunded: Decimal
    charged_back: Decimal

    @property
    def key(self) -> str:
        return self.id

    @property
    def label(self) -> str:
        return self.id

    @property
    def covered(self) -> Decimal:
        """Сколько уже вернулось держателю карты: возвраты + чарджбэки."""
        return self.refunded + self.charged_back

    def comparable(self) -> Mapping[str, object]:
        fields = {"card_token": self.card, "merchant_name": self.merchant,
                  "purchase_date_utc": self.date, "currency": self.currency}
        fields |= {ref.kind.value: ref.value for ref in self.refs if ref.kind is RefKind.ARN}
        return fields


@dataclass(frozen=True)
class CorruptTransaction:
    source: RawRow
    refs: tuple[TxnRef, ...]
    invalid_columns: tuple[str, ...]
    parsed: Mapping[str, object]      # то, что разобралось

    @property
    def key(self) -> str:
        return next((ref.value for ref in self.refs if ref.kind is RefKind.ID), f"row:{self.source.row}")

    @property
    def label(self) -> str:
        return next((ref.value for ref in self.refs if ref.kind is RefKind.ID), f"row {self.source.row}")

    def comparable(self) -> Mapping[str, object]:
        fields = {name: self.parsed[col] for col, name in _COMPARABLE.items() if col in self.parsed}
        fields |= {ref.kind.value: ref.value for ref in self.refs if ref.kind is RefKind.ARN}
        return fields


Transaction = ValidTransaction | CorruptTransaction


def parse_transaction(row: RawRow) -> Transaction:
    parsed, errors = p.parse_fields(row.values, PARSERS)
    errors += p.finer_than_currency(parsed, AMOUNT_COLUMNS)
    refs = references(row.values)
    if errors:
        return CorruptTransaction(row, refs, errors, parsed)
    return ValidTransaction(
        source=row, refs=refs,
        id=parsed["transaction_id"], date=parsed["transaction_time_utc"],
        merchant=parsed["merchant_name"], card=parsed["card_token"], card_scheme=parsed["card_scheme"],
        amount=parsed["amount"], currency=parsed["currency"], status=TxnStatus(parsed["status"]),
        refunded=parsed["refunded_amount"], charged_back=parsed["charged_back_amount"],
    )
