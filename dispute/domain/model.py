"""Доменные объекты: заявка, транзакция и решение по заявке."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from . import reasons
from .normalize import (
    is_currency_code, parse_amount, parse_date, parse_datetime, text, upper,
)
from .reasons import Code, Impact


class Verdict(StrEnum):
    AUTO = "AUTO"
    MANUAL = "MANUAL"


class MatchMethod(StrEnum):
    TRANSACTION_ID = "TRANSACTION_ID"
    ARN = "ARN"
    ATTRIBUTES = "ATTRIBUTES"
    NONE = "NONE"


class LinkRole(StrEnum):
    REFERENCED_BY_ID = "REFERENCED_BY_ID"
    REFERENCED_BY_ARN = "REFERENCED_BY_ARN"
    MATCHED_BY_ATTRIBUTES = "MATCHED_BY_ATTRIBUTES"
    CANDIDATE = "CANDIDATE"


class Reason(StrEnum):
    """Значения поля `reason` заявки."""
    UNRECOGNIZED_TRANSACTION = "UNRECOGNIZED_TRANSACTION"
    FRAUD_SUSPECTED = "FRAUD_SUSPECTED"
    WITHDRAWN = "WITHDRAWN"


class TxnStatus(StrEnum):
    SETTLED = "SETTLED"
    REFUNDED = "REFUNDED"
    PENDING = "PENDING"
    DECLINED = "DECLINED"


CARD_SCHEMES = {"VISA", "MASTERCARD"}

# Формат входных файлов (спека: «Входные данные»)
COMPLAINT_COLUMNS = [
    "complaint_id", "received_time_utc", "transaction_id", "acquirer_reference",
    "purchase_date_utc", "merchant_name", "card_token", "disputed_amount",
    "currency", "reason", "notes",
]
COMPLAINT_REQUIRED = [
    "complaint_id", "received_time_utc", "purchase_date_utc", "merchant_name",
    "card_token", "disputed_amount", "currency", "reason",
]
TXN_COLUMNS = [
    "transaction_id", "merchant_order_id", "acquirer_reference", "transaction_time_utc",
    "merchant_name", "card_token", "card_scheme", "amount", "currency", "status",
    "refunded_amount", "charged_back_amount",
]
TXN_REQUIRED = [
    "transaction_id", "transaction_time_utc", "merchant_name", "card_token",
    "card_scheme", "amount", "currency", "status",
]


@dataclass(frozen=True)
class RawRow:
    """Строка входного файла как есть: номер строки (заголовок = 1) и значения по колонкам."""
    row: int
    values: dict


@dataclass
class Complaint:
    """Заявка после нормализации. None в поле — значение пустое или не разобралось."""
    row: int
    raw: dict
    complaint_id: str | None
    received: datetime | None
    transaction_id: str | None
    arn: str | None
    purchase_date: date | None
    merchant: str | None
    card: str | None
    amount: Decimal | None
    currency: str | None
    reason: str | None

    @classmethod
    def from_raw(cls, r: RawRow) -> Complaint:
        v = r.values
        return cls(
            row=r.row, raw=v,
            complaint_id=text(v.get("complaint_id")),
            received=parse_datetime(v.get("received_time_utc")),
            transaction_id=text(v.get("transaction_id")),
            arn=text(v.get("acquirer_reference")),
            purchase_date=parse_date(v.get("purchase_date_utc")),
            merchant=text(v.get("merchant_name")),
            card=text(v.get("card_token")),
            amount=parse_amount(v.get("disputed_amount")),
            currency=upper(v.get("currency")),
            reason=text(v.get("reason")),
        )

    def fingerprint(self) -> dict[str, str]:
        """Нормализованные значения всех колонок — для сравнения копий."""
        out = {}
        for col in COMPLAINT_COLUMNS:
            value = self.raw.get(col)
            amount = parse_amount(value) if col == "disputed_amount" else None
            out[col] = str(amount) if amount is not None else (text(value) or "")
        out["currency"] = out["currency"].upper()
        return out


@dataclass
class Transaction:
    """Транзакция PSP. Строка с ошибками формата остаётся в поиске; ошибки — в `format_errors`."""
    row: int
    raw: dict
    id: str | None
    arn: str | None
    date: date | None
    merchant: str | None
    card: str | None
    amount: Decimal | None
    currency: str | None
    status: str | None
    refunded: Decimal | None        # None — значение не разобралось
    charged_back: Decimal | None
    format_errors: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return self.id or f"row:{self.row}"

    @classmethod
    def from_raw(cls, r: RawRow) -> Transaction:
        v = r.values
        time = parse_datetime(v.get("transaction_time_utc"))
        scheme = upper(v.get("card_scheme"))
        refunded, refunded_ok = _optional_amount(v.get("refunded_amount"))
        charged_back, charged_back_ok = _optional_amount(v.get("charged_back_amount"))
        t = cls(
            row=r.row, raw=v,
            id=text(v.get("transaction_id")),
            arn=text(v.get("acquirer_reference")),
            date=time.date() if time else None,
            merchant=text(v.get("merchant_name")),
            card=text(v.get("card_token")),
            amount=parse_amount(v.get("amount")),
            currency=upper(v.get("currency")),
            status=upper(v.get("status")),
            refunded=refunded,
            charged_back=charged_back,
        )
        checks = {
            "transaction_id": t.id is not None,
            "transaction_time_utc": time is not None,
            "merchant_name": t.merchant is not None,
            "card_token": t.card is not None,
            "card_scheme": scheme in CARD_SCHEMES,
            "amount": t.amount is not None and t.amount > 0,
            "currency": is_currency_code(t.currency),
            "status": t.status in TxnStatus.__members__,
            "refunded_amount": refunded_ok,
            "charged_back_amount": charged_back_ok,
        }
        t.format_errors = [name for name, ok in checks.items() if not ok]
        return t


def _optional_amount(value) -> tuple[Decimal | None, bool]:
    """Пусто = 0; иначе число ≥ 0."""
    if text(value) is None:
        return Decimal("0.00"), True
    amount = parse_amount(value)
    if amount is None or amount < 0:
        return None, False
    return amount, True


@dataclass(frozen=True)
class Link:
    role: LinkRole
    transaction: Transaction


@dataclass
class Decision:
    """Решение по одной заявке: сработавшие коды, связанные транзакции, способ сопоставления."""
    complaint: Complaint
    reasons: list[tuple[Code, dict]] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    match_method: MatchMethod = MatchMethod.NONE
    transaction: Transaction | None = None      # однозначно сопоставленная
    related: Complaint | None = None            # первая заявка для дублей и повторов
    threshold: Decimal | None = None            # применённый порог

    @property
    def verdict(self) -> Verdict:
        """Хоть один ручной код → MANUAL; иначе (только AUTO или закрывающие) → AUTO."""
        if any(reasons.impact(code) is Impact.MANUAL for code in self.codes):
            return Verdict.MANUAL
        return Verdict.AUTO

    @property
    def codes(self) -> list[Code]:
        return [code for code, _ in self.reasons]

    @property
    def texts(self) -> list[str]:
        return [reasons.render(code, params) for code, params in self.reasons]

    def add(self, code: Code, **params) -> None:
        self.reasons.append((code, params))

    def link(self, role: LinkRole, transactions) -> None:
        """Привязывает транзакции (внутри роли — по transaction_id), без повторов."""
        seen = {link.transaction.key for link in self.links}
        for t in sorted(transactions, key=lambda t: (t.id or "", t.row)):
            if t.key not in seen:
                self.links.append(Link(role, t))
                seen.add(t.key)
