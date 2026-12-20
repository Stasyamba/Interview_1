"""Общая логика обработки заявок (спека: «Общие правила обработки»).

Каждая заявка проходит пять этапов по порядку. Любой этап может закончить обработку —
тогда следующие этапы не выполняются. Детали каждого этапа — в одноимённом модуле.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..domain.model import Complaint, Decision, Transaction
from ..domain.settings import Settings
from ..ports import TransactionRepository
from . import assessment, dedup, matching, repeat, validation


def process(complaints: list[Complaint], transactions: TransactionRepository,
            settings: Settings) -> list[Decision]:
    """Решение по каждой заявке. Обрабатываем в порядке поступления, отдаём в порядке файла."""
    history = History()
    decisions: dict[int, Decision] = {}
    for complaint in processing_order(complaints):
        decision = decide(complaint, transactions, settings, history)
        history.remember(decision)
        decisions[complaint.row] = decision
    return [decisions[c.row] for c in complaints]


def decide(complaint: Complaint, transactions: TransactionRepository,
           settings: Settings, history: History) -> Decision:
    decision = Decision(complaint)

    # 1. Валидация: обязательные поля заполнены и в верном формате
    if validation.reject_invalid(complaint, decision, transactions):
        return decision

    # 2. Дедупликация: этот complaint_id уже встречался раньше
    if dedup.reject_copy(complaint, decision, history):
        return decision

    # 3. Сопоставление: ровно одна транзакция без противоречий с заявкой
    transaction = matching.find_transaction(complaint, decision, transactions)
    if transaction is None:
        return decision

    # 4. Повтор: на эту транзакцию уже была более ранняя заявка
    if repeat.reject_repeat(transaction, decision, history):
        return decision

    # 5. Оценка: причина заявки, статус и суммы транзакции → итоговые коды
    assessment.assess(complaint, transaction, decision, settings)
    return decision


def processing_order(complaints: list[Complaint]) -> list[Complaint]:
    """По received_time_utc, затем complaint_id, затем номер строки. Без времени — в конец."""
    return sorted(complaints, key=lambda c: (c.received or datetime.max, c.complaint_id or "", c.row))


@dataclass
class History:
    """Что этапы 2 и 4 знают о заявках, обработанных раньше текущей."""
    first_by_complaint_id: dict[str, Decision] = field(default_factory=dict)
    first_by_transaction: dict[str, Decision] = field(default_factory=dict)

    def first_with_complaint_id(self, complaint_id: str) -> Decision | None:
        return self.first_by_complaint_id.get(complaint_id)

    def first_for_transaction(self, transaction: Transaction) -> Decision | None:
        return self.first_by_transaction.get(transaction.key)

    def remember(self, decision: Decision) -> None:
        complaint_id = decision.complaint.complaint_id
        if complaint_id:
            self.first_by_complaint_id.setdefault(complaint_id, decision)
        # первой считается только заявка с однозначной транзакцией (даже если она ушла в MANUAL)
        if decision.transaction is not None:
            self.first_by_transaction.setdefault(decision.transaction.key, decision)
