"""Этап 1. Валидация строки заявки."""
from __future__ import annotations

from ..domain.model import Complaint, Decision, LinkRole
from ..domain.normalize import is_currency_code
from ..domain.reasons import Code
from ..ports import TransactionRepository


def reject_invalid(complaint: Complaint, decision: Decision, transactions: TransactionRepository) -> bool:
    """Есть ошибки → INVALID_INPUT, конец обработки. Найденная по ID транзакция прикладывается для оператора."""
    errors = invalid_fields(complaint)
    if not errors:
        return False
    decision.add(Code.INVALID_INPUT, fields=", ".join(errors))
    if complaint.transaction_id:
        found = transactions.get_by_id(complaint.transaction_id)
        if found:
            decision.link(LinkRole.REFERENCED_BY_ID, [found])
    return True


def invalid_fields(c: Complaint) -> list[str]:
    """Обязательные поля, которые пусты или не в формате. Неизвестный reason — не ошибка (это этап 5)."""
    checks = {
        "complaint_id": c.complaint_id is not None,
        "received_time_utc": c.received is not None,
        "purchase_date_utc": c.purchase_date is not None,
        "merchant_name": c.merchant is not None,
        "card_token": c.card is not None,
        "disputed_amount": c.amount is not None and c.amount > 0,
        "currency": is_currency_code(c.currency),
        "reason": c.reason is not None,
    }
    return [name for name, ok in checks.items() if not ok]
