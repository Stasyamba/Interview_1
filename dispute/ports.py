"""Контракты между правилами и внешним миром. Адаптеры реализуют их для конкретных источников."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Protocol

from .domain.model import Decision
from .domain.rows import RawRow, TxnRef
from .domain.settings import Settings
from .domain.transaction import Transaction


class InputFileError(Exception):
    """Ошибка уровня файла: запуск останавливается, результат не формируется."""

    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = tuple(errors)


class ComplaintSource(Protocol):
    name: str

    def read(self) -> tuple[RawRow, ...]: ...


class TransactionRepository(Protocol):
    """База транзакций PSP: только поисковые запросы, которые нужны сопоставлению."""
    name: str
    size: int
    columns: tuple[str, ...]          # исходные колонки — для листа Linked_Transactions

    def lookup(self, ref: TxnRef) -> tuple[Transaction, ...]:
        """По ID — не больше одной транзакции, по ARN — сколько найдётся."""
        ...

    def find_by_card_merchant(self, card: str, merchant: str) -> tuple[Transaction, ...]:
        """merchant сравнивается без учёта регистра."""
        ...

    def covers(self, day: date) -> bool:
        """Есть ли в базе данные за этот день. Для выгрузки — от самой ранней до самой поздней даты транзакции."""
        ...


@dataclass(frozen=True)
class RunReport:
    run_time: datetime
    settings: Settings
    source_name: str
    source_size: int
    transactions: TransactionRepository
    decisions: tuple[Decision, ...]


class ResultSink(Protocol):
    def write(self, report: RunReport) -> Path: ...
