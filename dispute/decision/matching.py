"""Этап 3. Сопоставление заявки с транзакцией.

Поиск по трём признакам в порядке приоритета: transaction_id → ARN → атрибуты.
Заявка сопоставлена, только если транзакция одна и ни одно заполненное поле ей не противоречит.
"""
from __future__ import annotations

from ..domain.model import Complaint, Decision, LinkRole, MatchMethod, Transaction
from ..domain.reasons import Code
from ..ports import TransactionRepository

# Поля, по которым заявка не должна противоречить найденной транзакции
CONSISTENCY_FIELDS = ["card_token", "merchant_name", "purchase_date_utc", "currency"]


def find_transaction(complaint: Complaint, decision: Decision,
                     transactions: TransactionRepository) -> Transaction | None:
    """Однозначная транзакция или None (тогда код этапа уже записан в decision)."""
    if complaint.transaction_id:
        by_id = transactions.get_by_id(complaint.transaction_id)
        if by_id:
            return _match_by_transaction_id(complaint, by_id, decision, transactions)

    by_arn = transactions.find_by_arn(complaint.arn) if complaint.arn else []
    if by_arn:
        return _match_by_arn(complaint, by_arn, decision)

    return _match_by_attributes(complaint, decision, transactions)


# 3.1 -------------------------------------------------------------------------

def _match_by_transaction_id(c: Complaint, t: Transaction, decision: Decision,
                             transactions: TransactionRepository) -> Transaction | None:
    decision.link(LinkRole.REFERENCED_BY_ID, [t])
    if c.arn:  # ARN может указывать на другую транзакцию — её тоже показываем оператору
        decision.link(LinkRole.REFERENCED_BY_ARN, transactions.find_by_arn(c.arn))
    return _accept_if_consistent(c, t, decision, ["acquirer_reference", *CONSISTENCY_FIELDS],
                                 MatchMethod.TRANSACTION_ID)


# 3.2 -------------------------------------------------------------------------

def _match_by_arn(c: Complaint, found: list[Transaction], decision: Decision) -> Transaction | None:
    if c.transaction_id:  # ID заполнен, но такой транзакции нет
        decision.link(LinkRole.REFERENCED_BY_ARN, found)
        decision.add(Code.DATA_CONFLICT, fields=f"transaction_id ({c.transaction_id} не найден)")
        return None
    if len(found) > 1:
        decision.link(LinkRole.CANDIDATE, found)
        decision.add(Code.AMBIGUOUS_MATCH, n=len(found))
        return None
    decision.link(LinkRole.REFERENCED_BY_ARN, found)
    return _accept_if_consistent(c, found[0], decision, CONSISTENCY_FIELDS, MatchMethod.ARN)


# 3.3 -------------------------------------------------------------------------

def _match_by_attributes(c: Complaint, decision: Decision,
                         transactions: TransactionRepository) -> Transaction | None:
    same_card_merchant = transactions.find_by_card_merchant(c.card, c.merchant)
    exact = [t for t in same_card_merchant if _is_exact(c, t)]
    unresolved_refs = [f"{name} ({value} не найден)"
                       for name, value in (("transaction_id", c.transaction_id), ("acquirer_reference", c.arn))
                       if value]

    if len(exact) == 1 and not unresolved_refs:
        decision.link(LinkRole.MATCHED_BY_ATTRIBUTES, exact)
        decision.match_method = MatchMethod.ATTRIBUTES
        decision.transaction = exact[0]
        return exact[0]
    if len(exact) == 1:
        decision.link(LinkRole.CANDIDATE, exact)
        decision.add(Code.DATA_CONFLICT, fields="; ".join(unresolved_refs))
    elif len(exact) > 1:
        decision.link(LinkRole.CANDIDATE, exact)
        decision.add(Code.AMBIGUOUS_MATCH, n=len(exact))
    elif same_card_merchant:
        decision.link(LinkRole.CANDIDATE, same_card_merchant)
        decision.add(Code.NO_EXACT_MATCH, n=len(same_card_merchant))
    else:
        decision.add(Code.TXN_NOT_FOUND)
    return None


def _is_exact(c: Complaint, t: Transaction) -> bool:
    """Карта и мерчант уже совпали в запросе; остаются дата, валюта и сумма."""
    return t.date == c.purchase_date and t.currency == c.currency and t.amount == c.amount


# согласованность --------------------------------------------------------------

def _accept_if_consistent(c: Complaint, t: Transaction, decision: Decision,
                          fields: list[str], method: MatchMethod) -> Transaction | None:
    conflicts = conflicting_fields(c, t, fields)
    if conflicts:
        decision.add(Code.DATA_CONFLICT, fields="; ".join(conflicts))
        return None
    decision.match_method = method
    decision.transaction = t
    return t


def conflicting_fields(c: Complaint, t: Transaction, fields: list[str]) -> list[str]:
    """Расхождение — оба значения заполнены и не совпадают. Пустое поле расхождением не считается."""
    pairs = {
        "acquirer_reference": (c.arn, t.arn, c.arn, t.arn),
        "card_token": (c.card, t.card, c.card, t.card),
        "merchant_name": (_lower(c.merchant), _lower(t.merchant), c.merchant, t.merchant),
        "purchase_date_utc": (c.purchase_date, t.date, c.purchase_date, t.date),
        "currency": (c.currency, t.currency, c.currency, t.currency),
    }
    out = []
    for name in fields:
        mine, theirs, shown_mine, shown_theirs = pairs[name]
        if mine is not None and theirs is not None and mine != theirs:
            out.append(f"{name} ({shown_mine} в заявке, {shown_theirs} в транзакции)")
    return out


def _lower(s: str | None) -> str | None:
    return s.lower() if s else None
