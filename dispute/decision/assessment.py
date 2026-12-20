"""Этап 5. Оценка заявки по причине, статусу и суммам транзакции.

Отзыв заканчивает обработку сразу. Иначе выполняются все проверки, и в результат
попадают все сработавшие коды. Если не сработало ничего — основной поток по порогу.
Итоговый вердикт выводится из кодов (Decision.verdict).
"""
from __future__ import annotations

from ..domain.complaint import ComplaintReason, ValidComplaint
from ..domain.model import Decision, Match
from ..domain.reasons import Code, Finding
from ..domain.settings import Settings
from ..domain.transaction import CorruptTransaction, Transaction, TxnStatus, ValidTransaction

NOT_COMPLETED = (TxnStatus.DECLINED, TxnStatus.PENDING)


def assess(match: Match, settings: Settings) -> Decision:
    complaint, transaction = match.complaint, match.transaction
    if complaint.reason == ComplaintReason.WITHDRAWN:
        return Decision.for_match(match, Finding.of(Code.WITHDRAWN))

    findings = (*check_reason(complaint), *check_transaction(complaint, transaction))
    if not findings:
        findings = (main_flow(complaint, settings),)
    return Decision.for_match(match, *findings)


def check_reason(c: ValidComplaint) -> tuple[Finding, ...]:
    if c.reason == ComplaintReason.FRAUD_SUSPECTED:
        return (Finding.of(Code.UNCONFIRMED_FRAUD),)
    if c.reason not in set(ComplaintReason):
        return (Finding.of(Code.UNKNOWN_REASON, reason=c.reason),)
    return ()


def check_transaction(c: ValidComplaint, t: Transaction) -> tuple[Finding, ...]:
    if isinstance(t, CorruptTransaction):
        what = "; ".join(f"неверный формат поля {col}" for col in t.invalid_columns)
        return (Finding.of(Code.TXN_DATA_INCONSISTENT, what=what),)
    return (*check_status(t), *check_integrity(t), *check_amounts(c, t))


def check_status(t: ValidTransaction) -> tuple[Finding, ...]:
    if t.status == TxnStatus.DECLINED:
        return (Finding.of(Code.TXN_DECLINED),)
    if t.status == TxnStatus.PENDING:
        return (Finding.of(Code.TXN_PENDING),)
    return ()


def check_integrity(t: ValidTransaction) -> tuple[Finding, ...]:
    problems = []
    if t.status in NOT_COMPLETED and t.covered > 0:
        problems.append(f"статус {t.status} при возвратах/чарджбэках {t.covered:.2f}")
    if t.status == TxnStatus.REFUNDED and t.refunded == 0:
        problems.append("статус REFUNDED при refunded_amount = 0")
    if t.covered > t.amount:
        problems.append(f"покрытая сумма {t.covered:.2f} больше суммы платежа {t.amount:.2f}")
    return (Finding.of(Code.TXN_DATA_INCONSISTENT, what="; ".join(problems)),) if problems else ()


def check_amounts(c: ValidComplaint, t: ValidTransaction) -> tuple[Finding, ...]:
    """Сумма заявки против суммы платежа и покрытие (возвраты + чарджбэки)."""
    p = {"amount": t.amount, "disputed_amount": c.amount,
         "refunded_amount": t.refunded, "charged_back_amount": t.charged_back}
    rules = [
        (c.amount > t.amount, Code.AMOUNT_EXCEEDS_TRANSACTION),
    ]
    if t.status not in NOT_COMPLETED:
        full = t.covered >= t.amount
        rules += [
            (full and t.refunded > 0, Code.ALREADY_REFUNDED),            # полное покрытие — закрывающие
            (full and t.charged_back > 0, Code.ALREADY_CHARGED_BACK),
            (not full and t.refunded > 0, Code.PARTIAL_REFUND),          # частичное покрытие
            (not full and t.charged_back > 0, Code.PARTIAL_CHARGEBACK),
            (not full and c.amount < t.amount, Code.PARTIAL_DISPUTE),    # заявка на часть суммы
        ]
    return tuple(Finding.of(code, **p) for fired, code in rules if fired)


def main_flow(c: ValidComplaint, settings: Settings) -> Finding:
    """Строго ниже порога валюты → REFUND_RECOMMENDED; иначе и без порога → EVIDENCE_REQUIRED."""
    if c.currency not in settings.refund_thresholds:
        return Finding.of(Code.EVIDENCE_REQUIRED, disputed_amount=c.amount, threshold="не задан")
    threshold = settings.refund_thresholds[c.currency]
    code = Code.REFUND_RECOMMENDED if c.amount < threshold else Code.EVIDENCE_REQUIRED
    return Finding.of(code, disputed_amount=c.amount, threshold=threshold)
