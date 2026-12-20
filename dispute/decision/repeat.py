"""Этап 4. Повторная заявка на ту же транзакцию."""
from __future__ import annotations

from ..domain.complaint import complaint_id_of
from ..domain.model import Decision, Match, Related
from ..domain.reasons import Code, Finding
from .earlier import Earlier


def check(match: Match, earlier: Earlier) -> Decision | Match:
    """Более ранняя заявка уже сопоставлена с этой транзакцией → REPEAT_FOR_TRANSACTION (AUTO)."""
    key = match.transaction.key
    if key not in earlier.by_transaction:
        return match
    first = earlier.by_transaction[key].source
    finding = Finding.of(Code.REPEAT_FOR_TRANSACTION,
                         transaction_id=match.transaction.label, complaint_id=complaint_id_of(first))
    return Decision.for_match(match, finding, related=Related.to(first))
