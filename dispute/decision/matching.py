"""Этап 3. Сопоставление заявки с транзакцией.

Поиск по трём признакам в порядке приоритета: transaction_id → ARN → атрибуты.
Заявка сопоставлена, только если транзакция одна и ни одно заполненное поле ей не противоречит.
"""
from __future__ import annotations

from ..domain.complaint import ValidComplaint
from ..domain.model import Decision, Link, LinkRole, Match, MatchMethod, with_links
from ..domain.reasons import Code, Finding
from ..domain.rows import RefKind, TxnRef
from ..domain.transaction import Transaction, ValidTransaction
from ..ports import TransactionRepository

# Поля, по которым заявка не должна противоречить найденной транзакции
CONSISTENCY_FIELDS = ("card_token", "merchant_name", "purchase_date_utc", "currency")


def find(complaint: ValidComplaint, transactions: TransactionRepository) -> Decision | Match:
    found = {ref.kind: transactions.lookup(ref) for ref in complaint.refs}
    by_id, by_arn = found.get(RefKind.ID, ()), found.get(RefKind.ARN, ())
    not_found = tuple(ref for ref in complaint.refs if not found[ref.kind])

    if by_id:
        return _by_transaction_id(complaint, by_id[0], by_arn)
    if by_arn:
        return _by_arn(complaint, by_arn, not_found)
    return _by_attributes(complaint, transactions, not_found)


# 3.1 -------------------------------------------------------------------------

def _by_transaction_id(c: ValidComplaint, t: Transaction, by_arn: tuple[Transaction, ...]) -> Decision | Match:
    # ARN может указывать на другую транзакцию — её тоже показываем оператору
    links = with_links(with_links((), LinkRole.REFERENCED_BY_ID, [t]), LinkRole.REFERENCED_BY_ARN, by_arn)
    return _accept_if_consistent(c, t, links, ("acquirer_reference", *CONSISTENCY_FIELDS), MatchMethod.TRANSACTION_ID)


# 3.2 -------------------------------------------------------------------------

def _by_arn(c: ValidComplaint, found: tuple[Transaction, ...], not_found: tuple[TxnRef, ...]) -> Decision | Match:
    if not_found:  # transaction_id заполнен, но такой транзакции нет
        return _unmatched(c, LinkRole.REFERENCED_BY_ARN, found,
                          Finding.of(Code.DATA_CONFLICT, fields=_describe_not_found(not_found)))
    if len(found) > 1:
        return _unmatched(c, LinkRole.CANDIDATE, found, Finding.of(Code.AMBIGUOUS_MATCH, n=len(found)))
    links = with_links((), LinkRole.REFERENCED_BY_ARN, found)
    return _accept_if_consistent(c, found[0], links, CONSISTENCY_FIELDS, MatchMethod.ARN)


# 3.3 -------------------------------------------------------------------------

def _by_attributes(c: ValidComplaint, transactions: TransactionRepository,
                   not_found: tuple[TxnRef, ...]) -> Decision | Match:
    same_card_merchant = transactions.find_by_card_merchant(c.card, c.merchant)
    exact = tuple(t for t in same_card_merchant if _is_exact(c, t))

    if len(exact) == 1 and not not_found:
        return Match(c, exact[0], MatchMethod.ATTRIBUTES,
                     with_links((), LinkRole.MATCHED_BY_ATTRIBUTES, exact))
    if len(exact) == 1:
        return _unmatched(c, LinkRole.CANDIDATE, exact,
                          Finding.of(Code.DATA_CONFLICT, fields=_describe_not_found(not_found)))
    if len(exact) > 1:
        return _unmatched(c, LinkRole.CANDIDATE, exact, Finding.of(Code.AMBIGUOUS_MATCH, n=len(exact)))
    if same_card_merchant:
        return _unmatched(c, LinkRole.CANDIDATE, same_card_merchant,
                          Finding.of(Code.NO_EXACT_MATCH, n=len(same_card_merchant)))
    return _nothing_found(c, transactions, not_found)


def _nothing_found(c: ValidComplaint, transactions: TransactionRepository,
                   not_found: tuple[TxnRef, ...]) -> Decision:
    """AUTO-закрытие только когда нет причин думать, что транзакция есть, но не попала в выгрузку."""
    reasons_to_check = []
    if not_found:  # эмитент назвал конкретную транзакцию, а её нет
        reasons_to_check.append(Finding.of(Code.DATA_CONFLICT, fields=_describe_not_found(not_found)))
    if not transactions.covers(c.purchase_date):
        reasons_to_check.append(Finding.of(Code.OUTSIDE_EXPORT_PERIOD, purchase_date=c.purchase_date))
    return Decision(c.source, tuple(reasons_to_check) or (Finding.of(Code.TXN_NOT_FOUND),))


def _is_exact(c: ValidComplaint, t: Transaction) -> bool:
    """Карта и мерчант уже совпали в запросе; остаются дата, валюта и сумма. Повреждённая — никогда."""
    return (isinstance(t, ValidTransaction)
            and t.date == c.purchase_date and t.currency == c.currency and t.amount == c.amount)


# общее -----------------------------------------------------------------------

def _accept_if_consistent(c: ValidComplaint, t: Transaction, links: tuple[Link, ...],
                          fields: tuple[str, ...], method: MatchMethod) -> Decision | Match:
    conflicts = conflicting_fields(c, t, fields)
    if conflicts:
        return Decision(c.source, (Finding.of(Code.DATA_CONFLICT, fields="; ".join(conflicts)),), links=links)
    return Match(c, t, method, links)


def _unmatched(c: ValidComplaint, role: LinkRole, transactions, finding: Finding) -> Decision:
    return Decision(c.source, (finding,), links=with_links((), role, transactions))


def conflicting_fields(c: ValidComplaint, t: Transaction, fields: tuple[str, ...]) -> list[str]:
    """Расхождение — оба значения заполнены и не совпадают. Незаполненное поле расхождением не считается."""
    mine, theirs = c.comparable(), t.comparable()
    return [f"{name} ({mine[name]} в заявке, {theirs[name]} в транзакции)"
            for name in fields
            if name in mine and name in theirs and _normalized(name, mine[name]) != _normalized(name, theirs[name])]


def _normalized(name: str, value: object) -> object:
    return value.lower() if name == "merchant_name" else value


def _describe_not_found(refs: tuple[TxnRef, ...]) -> str:
    return "; ".join(f"{ref.kind.value} ({ref.value} не найден)" for ref in refs)
