"""Контракты между правилами и внешним миром. Адаптеры реализуют их для конкретных источников."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from .domain.model import Decision, RawRow, Transaction
from .domain.settings import Settings


class InputFileError(Exception):
    """Ошибка уровня файла: запуск останавливается, результат не формируется."""

    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


class ComplaintSource(Protocol):
    name: str

    def read(self) -> list[RawRow]: ...


class TransactionRepository(Protocol):
    """База транзакций PSP: только поисковые запросы, которые нужны сопоставлению."""
    name: str
    size: int
    columns: list[str]          # исходные колонки — для листа Linked_Transactions

    def get_by_id(self, transaction_id: str) -> Transaction | None: ...

    def find_by_arn(self, arn: str) -> list[Transaction]: ...

    def find_by_card_merchant(self, card: str, merchant: str) -> list[Transaction]:
        """merchant сравнивается без учёта регистра."""
        ...


@dataclass(frozen=True)
class RunReport:
    run_time: datetime
    settings: Settings
    source_name: str
    source_size: int
    transactions: TransactionRepository
    decisions: list[Decision]


class ResultSink(Protocol):
    def write(self, report: RunReport) -> Path: ...
