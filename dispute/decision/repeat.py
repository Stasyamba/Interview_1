"""Этап 4. Повторная заявка на ту же транзакцию."""
from __future__ import annotations

from typing import TYPE_CHECKING

from ..domain.model import Decision, Transaction
from ..domain.reasons import Code

if TYPE_CHECKING:
    from .processor import History


def reject_repeat(transaction: Transaction, decision: Decision, history: History) -> bool:
    """Более ранняя заявка уже сопоставлена с этой транзакцией → REPEAT_FOR_TRANSACTION (AUTO)."""
    first = history.first_for_transaction(transaction)
    if first is None:
        return False
    decision.related = first.complaint
    decision.add(Code.REPEAT_FOR_TRANSACTION,
                 transaction_id=transaction.id, complaint_id=first.complaint.complaint_id)
    return True
