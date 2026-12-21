"""Общая логика обработки заявок (спека: «Общие правила обработки»).

Каждая заявка проходит пять этапов по порядку. Этап — чистая функция: возвращает либо
итоговое решение (обработка закончена), либо вход следующего этапа.
"""
from __future__ import annotations

from datetime import datetime
from types import MappingProxyType
from typing import TypeIs

from ..domain import parsing
from ..domain.complaint import complaint_id_of
from ..domain.model import Decision, Match
from ..domain.reasons import Code
from ..domain.rows import RawRow
from ..domain.settings import Settings
from ..ports import TransactionRepository
from . import assessment, dedup, matching, repeat, validation
from .earlier import Earlier


def process(rows: tuple[RawRow, ...], transactions: TransactionRepository,
            settings: Settings) -> tuple[Decision, ...]:
    """Решение по каждой строке. Обрабатываем в порядке поступления, отдаём в порядке файла."""
    by_complaint_id: dict[str, Decision] = {}
    by_transaction: dict[str, Decision] = {}
    earlier = Earlier(MappingProxyType(by_complaint_id), MappingProxyType(by_transaction))

    decisions: dict[int, Decision] = {}
    for row in processing_order(rows):
        decision = decide(row, transactions, settings, earlier)
        decisions[row.row] = decision
        # что запоминаем для следующих заявок
        if complaint_id := complaint_id_of(row):
            by_complaint_id.setdefault(complaint_id, decision)
        if is_first_candidate(decision):
            by_transaction.setdefault(decision.match.transaction.key, decision)
    return tuple(decisions[row.row] for row in rows)


def decide(row: RawRow, transactions: TransactionRepository, settings: Settings, earlier: Earlier) -> Decision:
    # 1. Валидация: обязательные поля заполнены и в верном формате
    complaint = validation.validate(row, transactions)
    if is_final(complaint):
        return complaint

    # 2. Дедупликация: этот complaint_id уже встречался раньше
    complaint = dedup.check(complaint, earlier)
    if is_final(complaint):
        return complaint

    # 3. Сопоставление: ровно одна транзакция без противоречий с заявкой
    match = matching.find(complaint, transactions)
    if is_final(match):
        return match

    # 4. Повтор: на эту транзакцию уже была более ранняя заявка
    match = repeat.check(match, earlier)
    if is_final(match):
        return match

    # 5. Оценка: причина заявки, статус и суммы транзакции → итоговые коды
    return assessment.assess(match, settings)


def is_first_candidate(decision: Decision) -> bool:
    """Может ли заявка быть первой на транзакцию (этап 4): сопоставлена однозначно и не отозвана."""
    return isinstance(decision.match, Match) and Code.WITHDRAWN not in decision.codes


def is_final(result: object) -> TypeIs[Decision]:
    return isinstance(result, Decision)


def processing_order(rows: tuple[RawRow, ...]) -> list[RawRow]:
    """По received_time_utc, затем complaint_id, затем номер строки. Без времени — в конец."""
    def key(row: RawRow):
        try:
            received = parsing.timestamp(row.values.get("received_time_utc"))
        except parsing.InvalidValue:
            received = datetime.max
        return received, complaint_id_of(row), row.row
    return sorted(rows, key=key)
