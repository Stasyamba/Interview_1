"""Сборщики тестовых данных.

Заявка и транзакция по умолчанию согласованы между собой: заявка на T1 / ARN1 проходит все
этапы и попадает в основной поток. Тест меняет только поля, которые проверяет.
"""
from __future__ import annotations

from pathlib import Path
from types import MappingProxyType

import openpyxl

from dispute.adapters.transactions_xlsx import InMemoryTransactions
from dispute.decision.earlier import Earlier
from dispute.decision.processor import process
from dispute.domain.complaint import ValidComplaint, parse_complaint
from dispute.domain.model import Decision, Match, MatchMethod
from dispute.domain.rows import RawRow
from dispute.domain.settings import Settings
from dispute.domain.transaction import Transaction, parse_transaction

ROOT = Path(__file__).resolve().parent.parent

COMPLAINT = dict(
    complaint_id="C1", received_time_utc="2026-10-01 10:00:00", transaction_id="T1",
    acquirer_reference="ARN1", purchase_date_utc="2026-09-30", merchant_name="Shop",
    card_token="CARD", disputed_amount=100, currency="EUR", reason="UNRECOGNIZED_TRANSACTION", notes="",
)
TXN = dict(
    transaction_id="T1", merchant_order_id="O1", acquirer_reference="ARN1",
    transaction_time_utc="2026-09-30 08:00:00", merchant_name="shop", card_token="CARD",
    card_scheme="VISA", amount=100, currency="EUR", status="SETTLED",
    refunded_amount=0, charged_back_amount=0,
)


def complaint_row(row: int = 2, **overrides) -> RawRow:
    return RawRow.of(row, {**COMPLAINT, **overrides})


def complaint(**overrides) -> ValidComplaint:
    parsed = parse_complaint(complaint_row(**overrides))
    assert isinstance(parsed, ValidComplaint), parsed
    return parsed


def txn(row: int = 2, **overrides) -> Transaction:
    return parse_transaction(RawRow.of(row, {**TXN, **overrides}))


def repo(*transactions: Transaction) -> InMemoryTransactions:
    return InMemoryTransactions(transactions)


def match(c: ValidComplaint | None = None, t: Transaction | None = None) -> Match:
    return Match(c or complaint(), t or txn(), MatchMethod.TRANSACTION_ID, ())


def earlier(by_complaint_id: dict | None = None, by_transaction: dict | None = None) -> Earlier:
    return Earlier(MappingProxyType(by_complaint_id or {}), MappingProxyType(by_transaction or {}))


def decide(*rows: RawRow, txns: tuple[Transaction, ...] = (), settings: Settings = Settings()) -> tuple[Decision, ...]:
    return process(rows, InMemoryTransactions(txns), settings)


def write_xlsx(path: Path, header, *rows) -> Path:
    wb = openpyxl.Workbook()
    wb.active.append(list(header))
    for r in rows:
        wb.active.append(list(r))
    wb.save(path)
    return path
