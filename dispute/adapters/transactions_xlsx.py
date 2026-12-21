"""Адаптер базы транзакций: выгрузка .xlsx, индексы в памяти → TransactionRepository.

Реальная БД реализует тот же контракт (ports.TransactionRepository) запросами по индексам.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from pathlib import Path

from ..domain.rows import RefKind, TxnRef
from ..domain.transaction import COLUMNS, REQUIRED_COLUMNS, Transaction, parse_transaction
from ..ports import InputFileError
from .xlsx_sheet import read_first_sheet


def load_transactions_xlsx(path: Path) -> InMemoryTransactions:
    sheet = read_first_sheet(path, REQUIRED_COLUMNS)
    transactions = tuple(parse_transaction(row) for row in sheet.rows)
    duplicates = _duplicate_ids(transactions)
    if duplicates:
        raise InputFileError([f"{sheet.name}: transaction_id {tid} повторяется (строки {rows})"
                              for tid, rows in duplicates.items()])
    extra = tuple(h for h in sheet.header if h and h not in COLUMNS)
    return InMemoryTransactions(transactions, columns=COLUMNS + extra, name=sheet.name)


class InMemoryTransactions:
    def __init__(self, transactions: Iterable[Transaction], columns: tuple[str, ...] = COLUMNS,
                 name: str = "memory"):
        transactions = tuple(transactions)
        self.name = name
        self.columns = columns
        self.size = len(transactions)
        self._by_ref: dict[TxnRef, tuple[Transaction, ...]] = {}
        self._by_card_merchant: dict[tuple[str, str], tuple[Transaction, ...]] = {}
        for t in transactions:
            for ref in t.refs:
                self._by_ref[ref] = self._by_ref.get(ref, ()) + (t,)
            card_merchant = _card_merchant(t)
            if card_merchant:
                self._by_card_merchant[card_merchant] = self._by_card_merchant.get(card_merchant, ()) + (t,)
        days = [d for t in transactions if isinstance(d := t.comparable().get("purchase_date_utc"), date)]
        self._period = (min(days), max(days)) if days else ()

    def lookup(self, ref: TxnRef) -> tuple[Transaction, ...]:
        return self._by_ref.get(ref, ())

    def find_by_card_merchant(self, card: str, merchant: str) -> tuple[Transaction, ...]:
        return self._by_card_merchant.get((card, merchant.lower()), ())

    def covers(self, day: date) -> bool:
        return bool(self._period) and self._period[0] <= day <= self._period[1]


def _card_merchant(t: Transaction) -> tuple[str, str] | tuple[()]:
    fields = t.comparable()
    if "card_token" in fields and "merchant_name" in fields:
        return fields["card_token"], fields["merchant_name"].lower()
    return ()


def _duplicate_ids(transactions: tuple[Transaction, ...]) -> dict[str, str]:
    rows: dict[str, list[int]] = {}
    for t in transactions:
        for ref in t.refs:
            if ref.kind is RefKind.ID:
                rows.setdefault(ref.value, []).append(t.source.row)
    return {tid: ", ".join(map(str, r)) for tid, r in rows.items() if len(r) > 1}
