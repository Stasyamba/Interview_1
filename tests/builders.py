"""Словарь тестов: из этих функций собираются шаги «Дано» и проверки «Тогда».

Значения по умолчанию согласованы: заявка C1 ссылается на транзакцию T1 (ARN1), сумма 100 EUR,
карта CARD в магазине Shop, покупка 2026-09-30. Такая пара проходит все этапы и попадает в
основной поток (EVIDENCE_REQUIRED: 100 не ниже порога 100). Тест задаёт только поля, которые проверяет.
"""
from __future__ import annotations

from decimal import Decimal
from itertools import count
from pathlib import Path
from types import MappingProxyType

import openpyxl

from dispute.adapters.transactions_xlsx import InMemoryTransactions
from dispute.decision.earlier import Earlier
from dispute.decision.processor import process
from dispute.domain.complaint import ValidComplaint, parse_complaint
from dispute.domain.model import Decision, Link, LinkRole, Match, MatchMethod
from dispute.domain.reasons import Code, Finding
from dispute.domain.rows import RawRow
from dispute.domain.settings import Settings
from dispute.domain.transaction import Transaction, parse_transaction

ROOT = Path(__file__).resolve().parent.parent

COMPLAINT_DEFAULTS = dict(
    complaint_id="C1", received_time_utc="2026-10-01 10:00:00", transaction_id="T1",
    acquirer_reference="ARN1", purchase_date_utc="2026-09-30", merchant_name="Shop",
    card_token="CARD", disputed_amount=100, currency="EUR", reason="UNRECOGNIZED_TRANSACTION", notes="",
)
TRANSACTION_DEFAULTS = dict(
    transaction_id="T1", merchant_order_id="O1", acquirer_reference="ARN1",
    transaction_time_utc="2026-09-30 08:00:00", merchant_name="shop", card_token="CARD",
    card_scheme="VISA", amount=100, currency="EUR", status="SETTLED",
    refunded_amount=0, charged_back_amount=0,
)
WITHOUT_REFERENCES = dict(transaction_id=None, acquirer_reference=None)
DEFAULT_SETTINGS = Settings()

_transaction_rows = count(2)


# Дано: заявки --------------------------------------------------------------------

def a_complaint(row: int = 2, **fields) -> RawRow:
    """Строка файла заявок как есть (row — номер строки в файле)."""
    return RawRow.of(row, {**COMPLAINT_DEFAULTS, **fields})


def a_valid_complaint(**fields) -> ValidComplaint:
    """Заявка, уже прошедшая этап 1."""
    parsed = parse_complaint(a_complaint(**fields))
    assert isinstance(parsed, ValidComplaint), f"заявка не прошла валидацию: {parsed}"
    return parsed


# Дано: транзакции ----------------------------------------------------------------

def a_transaction(transaction_id: str = "T1", **fields) -> Transaction:
    row = fields.pop("row", next(_transaction_rows))
    return parse_transaction(RawRow.of(row, {**TRANSACTION_DEFAULTS, "transaction_id": transaction_id, **fields}))


def transactions(*items: Transaction) -> InMemoryTransactions:
    """База транзакций, в которой есть только эти транзакции."""
    return InMemoryTransactions(items)


def a_match(complaint: ValidComplaint = a_valid_complaint(),
            transaction: Transaction = a_transaction()) -> Match:
    """Итог этапа 3: заявка однозначно сопоставлена с транзакцией по transaction_id."""
    return Match(complaint, transaction, MatchMethod.TRANSACTION_ID, ())


def settings_with_thresholds(**thresholds) -> Settings:
    return Settings(refund_thresholds=MappingProxyType({k: Decimal(v) for k, v in thresholds.items()}))


# Дано: более ранние заявки ---------------------------------------------------------

def an_earlier_decision(complaint: RawRow, code: Code = Code.EVIDENCE_REQUIRED,
                        linked: tuple[Transaction, ...] = ()) -> Decision:
    """Решение, уже принятое по более ранней заявке."""
    return Decision(complaint, (Finding.of(code),),
                    links=tuple(Link(LinkRole.REFERENCED_BY_ID, t) for t in linked))


def no_earlier_complaints() -> Earlier:
    return Earlier(MappingProxyType({}), MappingProxyType({}))


def earlier_complaints(by_complaint_id: dict | None = None, by_transaction: dict | None = None) -> Earlier:
    return Earlier(MappingProxyType(by_complaint_id or {}), MappingProxyType(by_transaction or {}))


# Когда ------------------------------------------------------------------------------

def process_complaints(*rows: RawRow, known_transactions: tuple[Transaction, ...] = (),
                       settings: Settings = DEFAULT_SETTINGS) -> tuple[Decision, ...]:
    """Полный прогон пяти этапов по строкам файла заявок."""
    return process(rows, InMemoryTransactions(known_transactions), settings)


# Тогда ------------------------------------------------------------------------------

def links_of(result) -> list[tuple[str, str]]:
    """Привязанные транзакции как пары (роль, transaction_id)."""
    return [(link.role.value, link.transaction.label) for link in result.links]


def param_of(decision: Decision, name: str):
    """Значение, подставленное в текст первого кода (например, список полей)."""
    return decision.findings[0].params[name]


# Файлы ------------------------------------------------------------------------------

def write_xlsx(path: Path, header, *rows) -> Path:
    wb = openpyxl.Workbook()
    wb.active.append(list(header))
    for r in rows:
        wb.active.append(list(r))
    wb.save(path)
    return path
