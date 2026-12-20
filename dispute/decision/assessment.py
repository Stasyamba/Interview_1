"""Этап 5. Оценка заявки по причине, статусу и суммам транзакции.

Отзыв заканчивает обработку сразу. Иначе выполняются все проверки, и в результат
попадают все сработавшие коды. Если не сработало ничего — основной поток по порогу.
Итоговый вердикт выводится из кодов (Decision.verdict).
"""
from __future__ import annotations

from decimal import Decimal

from ..domain.model import Complaint, Decision, Reason, Transaction, TxnStatus
from ..domain.normalize import fmt
from ..domain.reasons import Code
from ..domain.settings import Settings

NOT_COMPLETED = (TxnStatus.DECLINED, TxnStatus.PENDING)


def assess(complaint: Complaint, transaction: Transaction, decision: Decision, settings: Settings) -> None:
    if complaint.reason == Reason.WITHDRAWN:
        decision.add(Code.WITHDRAWN)
        return

    check_reason(complaint, decision)
    check_status(transaction, decision)
    check_integrity(transaction, decision)
    check_amounts(complaint, transaction, decision)

    if not decision.reasons:
        main_flow(complaint, decision, settings)


def check_reason(c: Complaint, decision: Decision) -> None:
    if c.reason == Reason.FRAUD_SUSPECTED:
        decision.add(Code.UNCONFIRMED_FRAUD)
    elif c.reason not in Reason.__members__:
        decision.add(Code.UNKNOWN_REASON, reason=c.reason)


def check_status(t: Transaction, decision: Decision) -> None:
    if t.status == TxnStatus.DECLINED:
        decision.add(Code.TXN_DECLINED)
    elif t.status == TxnStatus.PENDING:
        decision.add(Code.TXN_PENDING)


def check_integrity(t: Transaction, decision: Decision) -> None:
    problems = [f"неверный формат поля {name}" for name in t.format_errors]
    covered = _covered(t)
    if covered is not None:
        if t.status in NOT_COMPLETED and covered > 0:
            problems.append(f"статус {t.status} при возвратах/чарджбэках {fmt(covered)}")
        if t.status == TxnStatus.REFUNDED and t.refunded == 0:
            problems.append("статус REFUNDED при refunded_amount = 0")
        if covered > t.amount:
            problems.append(f"покрытая сумма {fmt(covered)} больше суммы платежа {fmt(t.amount)}")
    if problems:
        decision.add(Code.TXN_DATA_INCONSISTENT, what="; ".join(problems))


def check_amounts(c: Complaint, t: Transaction, decision: Decision) -> None:
    """Сумма заявки против суммы платежа и покрытие (возвраты + чарджбэки)."""
    p = {"amount": fmt(t.amount), "disputed_amount": fmt(c.amount),
         "refunded_amount": fmt(t.refunded), "charged_back_amount": fmt(t.charged_back)}

    if t.amount is not None and c.amount > t.amount:
        decision.add(Code.AMOUNT_EXCEEDS_TRANSACTION, **p)

    covered = _covered(t)
    if covered is None or t.status in NOT_COMPLETED:
        return
    if covered >= t.amount:                       # полное покрытие — закрывающие коды
        if t.refunded > 0:
            decision.add(Code.ALREADY_REFUNDED, **p)
        if t.charged_back > 0:
            decision.add(Code.ALREADY_CHARGED_BACK, **p)
    else:                                         # частичное покрытие или частичная заявка
        if t.refunded > 0:
            decision.add(Code.PARTIAL_REFUND, **p)
        if t.charged_back > 0:
            decision.add(Code.PARTIAL_CHARGEBACK, **p)
        if c.amount < t.amount:
            decision.add(Code.PARTIAL_DISPUTE, **p)


def main_flow(c: Complaint, decision: Decision, settings: Settings) -> None:
    """Ниже порога валюты → REFUND_RECOMMENDED, иначе (и без порога) → EVIDENCE_REQUIRED."""
    threshold = settings.threshold_for(c.currency)
    decision.threshold = threshold
    params = {"disputed_amount": fmt(c.amount),
              "threshold": fmt(threshold) if threshold is not None else "не задан"}
    if threshold is not None and c.amount < threshold:
        decision.add(Code.REFUND_RECOMMENDED, **params)
    else:
        decision.add(Code.EVIDENCE_REQUIRED, **params)


def _covered(t: Transaction) -> Decimal | None:
    """refunded + charged_back; None, если суммы транзакции не разобрались."""
    if t.amount is None or t.refunded is None or t.charged_back is None:
        return None
    return t.refunded + t.charged_back
