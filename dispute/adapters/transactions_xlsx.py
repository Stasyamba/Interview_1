"""Адаптер базы транзакций: выгрузка .xlsx, индексы в памяти → TransactionRepository.

Реальная БД реализует тот же контракт (ports.TransactionRepository) запросами по индексам.
"""
from __future__ import annotations

from pathlib import Path

from ..domain.model import TXN_COLUMNS, TXN_REQUIRED, Transaction
from ..ports import InputFileError
from .xlsx_sheet import read_first_sheet


def load_transactions_xlsx(path: Path) -> InMemoryTransactions:
    sheet = read_first_sheet(path, TXN_REQUIRED)
    transactions = [Transaction.from_raw(r) for r in sheet.rows]
    duplicates = _duplicate_ids(transactions)
    if duplicates:
        raise InputFileError([f"{sheet.name}: transaction_id {tid} повторяется (строки {rows})"
                              for tid, rows in duplicates.items()])
    extra = [h for h in sheet.header if h and h not in TXN_COLUMNS]
    return InMemoryTransactions(transactions, columns=TXN_COLUMNS + extra, name=sheet.name)


class InMemoryTransactions:
    def __init__(self, transactions: list[Transaction], columns: list[str] = TXN_COLUMNS, name: str = "memory"):
        self.name = name
        self.columns = columns
        self.size = len(transactions)
        self._by_id = {t.id: t for t in transactions if t.id}
        self._by_arn: dict[str, list[Transaction]] = {}
        self._by_card_merchant: dict[tuple[str, str], list[Transaction]] = {}
        for t in transactions:
            if t.arn:
                self._by_arn.setdefault(t.arn, []).append(t)
            if t.card and t.merchant:
                self._by_card_merchant.setdefault((t.card, t.merchant.lower()), []).append(t)

    def get_by_id(self, transaction_id: str) -> Transaction | None:
        return self._by_id.get(transaction_id)

    def find_by_arn(self, arn: str) -> list[Transaction]:
        return list(self._by_arn.get(arn, []))

    def find_by_card_merchant(self, card: str, merchant: str) -> list[Transaction]:
        return list(self._by_card_merchant.get((card, merchant.lower()), []))


def _duplicate_ids(transactions: list[Transaction]) -> dict[str, str]:
    rows: dict[str, list[int]] = {}
    for t in transactions:
        if t.id:
            rows.setdefault(t.id, []).append(t.row)
    return {tid: ", ".join(map(str, r)) for tid, r in rows.items() if len(r) > 1}
