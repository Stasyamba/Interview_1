"""Этап 4. Повторная заявка на ту же транзакцию."""
from __future__ import annotations

from ..domain import parsing
from ..domain.complaint import complaint_id_of
from ..domain.model import Decision, Match, Related
from ..domain.reasons import Code, Finding
from .earlier import Earlier


def check(match: Match, earlier: Earlier) -> Decision | Match:
    """Более ранняя заявка уже сопоставлена с этой транзакцией → повтор.

    Та же сумма — REPEAT_FOR_TRANSACTION (AUTO), другая — REPEAT_DIFFERENT_AMOUNT (MANUAL).
    """
    key = match.transaction.key
    if key not in earlier.by_transaction:
        return match
    first = earlier.by_transaction[key].source
    first_amount = parsing.amount(first.values.get("disputed_amount"))
    about = dict(transaction_id=match.transaction.label, complaint_id=complaint_id_of(first))
    if first_amount == match.complaint.amount:
        finding = Finding.of(Code.REPEAT_FOR_TRANSACTION, **about)
    else:
        finding = Finding.of(Code.REPEAT_DIFFERENT_AMOUNT, **about,
                             disputed_amount=match.complaint.amount, first_amount=first_amount)
    return Decision.for_match(match, finding, related=Related.to(first))
