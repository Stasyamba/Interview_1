"""Этап 1. Валидация строки заявки."""
from __future__ import annotations

from ..domain.complaint import InvalidComplaint, ValidComplaint, parse_complaint
from ..domain.model import Decision, LinkRole, with_links
from ..domain.reasons import Code, Finding
from ..domain.rows import RawRow, RefKind
from ..ports import TransactionRepository


def validate(row: RawRow, transactions: TransactionRepository) -> Decision | ValidComplaint:
    complaint = parse_complaint(row)
    if isinstance(complaint, ValidComplaint):
        return complaint
    return reject(complaint, transactions)


def reject(c: InvalidComplaint, transactions: TransactionRepository) -> Decision:
    """INVALID_INPUT со списком полей; найденная по ID транзакция прикладывается для оператора."""
    referenced = [t for ref in c.refs if ref.kind is RefKind.ID for t in transactions.lookup(ref)]
    return Decision(
        c.source,
        (Finding.of(Code.INVALID_INPUT, fields=", ".join(c.invalid_columns)),),
        links=with_links((), LinkRole.REFERENCED_BY_ID, referenced),
    )
