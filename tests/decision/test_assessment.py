"""Модуль decision/assessment.py.

Спека: «Этап 5. Оценка» — отзыв, таблица проверок, вердикт, основной поток по порогу.
"""
from dataclasses import dataclass, field
from decimal import Decimal

import pytest

from dispute.decision.assessment import assess
from tests.builders import DEFAULT_SETTINGS, a_match, a_transaction, a_valid_complaint, settings_with_thresholds


def test_withdrawn_complaint_is_closed_before_any_checks():
    """«reason = WITHDRAWN → WITHDRAWN, AUTO, конец обработки»"""
    # Дано: держатель отозвал заявку, а платёж к тому же отклонён
    match = a_match(a_valid_complaint(reason="WITHDRAWN"), a_transaction(status="DECLINED"))

    # Когда: оцениваем заявку
    decision = assess(match, DEFAULT_SETTINGS)

    # Тогда: только WITHDRAWN, автоматически
    assert (decision.codes, decision.verdict) == (["WITHDRAWN"], "AUTO")


@dataclass(frozen=True)
class Check:
    """Строка таблицы проверок спеки как сценарий."""
    rule: str
    complaint: dict = field(default_factory=dict)       # Дано: поля заявки
    transaction: dict = field(default_factory=dict)     # Дано: поля транзакции
    codes: tuple[str, ...] = ()                         # Тогда: все сработавшие коды


CHECKS = [
    Check("reason = FRAUD_SUSPECTED → UNCONFIRMED_FRAUD",
          complaint={"reason": "FRAUD_SUSPECTED"}, codes=("UNCONFIRMED_FRAUD",)),
    Check("reason не из списка → UNKNOWN_REASON",
          complaint={"reason": "OTHER"}, codes=("UNKNOWN_REASON",)),
    Check("status = DECLINED → TXN_DECLINED",
          transaction={"status": "DECLINED"}, codes=("TXN_DECLINED",)),
    Check("status = PENDING → TXN_PENDING",
          transaction={"status": "PENDING"}, codes=("TXN_PENDING",)),
    Check("DECLINED при ненулевых возвратах → TXN_DATA_INCONSISTENT",
          transaction={"status": "DECLINED", "refunded_amount": 10}, codes=("TXN_DECLINED", "TXN_DATA_INCONSISTENT")),
    Check("REFUNDED при refunded_amount = 0 → TXN_DATA_INCONSISTENT",
          transaction={"status": "REFUNDED", "refunded_amount": 0}, codes=("TXN_DATA_INCONSISTENT",)),
    Check("покрытая сумма больше amount → TXN_DATA_INCONSISTENT",
          transaction={"amount": 100, "refunded_amount": 120}, codes=("TXN_DATA_INCONSISTENT", "ALREADY_REFUNDED")),
    Check("значение в неверном формате → TXN_DATA_INCONSISTENT",
          transaction={"card_scheme": "AMEX"}, codes=("TXN_DATA_INCONSISTENT",)),
    Check("disputed_amount > amount → AMOUNT_EXCEEDS_TRANSACTION",
          complaint={"disputed_amount": 150}, transaction={"amount": 100}, codes=("AMOUNT_EXCEEDS_TRANSACTION",)),
    Check("полное покрытие возвратом → ALREADY_REFUNDED",
          transaction={"status": "REFUNDED", "amount": 100, "refunded_amount": 100}, codes=("ALREADY_REFUNDED",)),
    Check("полное покрытие чарджбэком → ALREADY_CHARGED_BACK",
          transaction={"amount": 100, "charged_back_amount": 100}, codes=("ALREADY_CHARGED_BACK",)),
    Check("частичный возврат → PARTIAL_REFUND",
          transaction={"amount": 100, "refunded_amount": 40}, codes=("PARTIAL_REFUND",)),
    Check("частичный чарджбэк → PARTIAL_CHARGEBACK",
          transaction={"amount": 100, "charged_back_amount": 40}, codes=("PARTIAL_CHARGEBACK",)),
    Check("заявка на часть суммы → PARTIAL_DISPUTE",
          complaint={"disputed_amount": 40}, transaction={"amount": 100}, codes=("PARTIAL_DISPUTE",)),
    Check("для DECLINED и PENDING покрытие не проверяется",
          complaint={"disputed_amount": 40}, transaction={"status": "PENDING"}, codes=("TXN_PENDING",)),
    Check("в результат попадают все сработавшие коды",
          complaint={"reason": "FRAUD_SUSPECTED", "disputed_amount": 40},
          transaction={"amount": 100, "refunded_amount": 30},
          codes=("UNCONFIRMED_FRAUD", "PARTIAL_REFUND", "PARTIAL_DISPUTE")),
]


@pytest.mark.parametrize("check", CHECKS, ids=[c.rule for c in CHECKS])
def test_check_from_spec_table(check):
    # Дано: заявка и транзакция из строки таблицы проверок
    match = a_match(a_valid_complaint(**check.complaint), a_transaction(**check.transaction))

    # Когда: оцениваем заявку
    decision = assess(match, DEFAULT_SETTINGS)

    # Тогда: сработали ровно эти коды
    assert decision.codes == list(check.codes)


class TestVerdict:
    """«Вердикт»: хоть один ручной код → MANUAL; только закрывающие → AUTO."""

    def test_closing_code_next_to_manual_one_gives_manual(self):
        # Дано: возврат больше суммы платежа — ALREADY_REFUNDED (закрывающий) + TXN_DATA_INCONSISTENT (ручной)
        match = a_match(transaction=a_transaction(amount=100, refunded_amount=120))

        # Когда: оцениваем заявку
        decision = assess(match, DEFAULT_SETTINGS)

        # Тогда: ручной разбор, в результате оба кода
        assert decision.verdict == "MANUAL"
        assert decision.codes == ["TXN_DATA_INCONSISTENT", "ALREADY_REFUNDED"]

    def test_only_closing_codes_give_auto(self):
        # Дано: деньги уже полностью возвращены
        match = a_match(transaction=a_transaction(status="REFUNDED", amount=100, refunded_amount=100))

        # Когда: оцениваем заявку
        decision = assess(match, DEFAULT_SETTINGS)

        # Тогда: закрывается автоматически
        assert (decision.codes, decision.verdict) == (["ALREADY_REFUNDED"], "AUTO")


class TestMainFlow:
    """«Не сработало ничего → основной поток, вердикт MANUAL», выбор по порогу валюты заявки."""

    @pytest.mark.parametrize("amount, expected_code", [
        (99.99, "REFUND_RECOMMENDED"),
        (100, "EVIDENCE_REQUIRED"),
        (100.01, "EVIDENCE_REQUIRED"),
    ], ids=["ниже порога → REFUND_RECOMMENDED",
            "равна порогу → EVIDENCE_REQUIRED (сравнение строгое)",
            "выше порога → EVIDENCE_REQUIRED"])
    def test_threshold_decides_between_refund_and_evidence(self, amount, expected_code):
        # Дано: порог EUR 100, заявка на всю сумму платежа — проверкам не за что зацепиться
        match = a_match(a_valid_complaint(currency="EUR", disputed_amount=amount),
                        a_transaction(currency="EUR", amount=amount))

        # Когда: оцениваем заявку
        decision = assess(match, settings_with_thresholds(EUR=100))

        # Тогда: код основного потока, ручной разбор, применённый порог записан
        assert (decision.codes, decision.verdict) == ([expected_code], "MANUAL")
        assert decision.findings[0].params["threshold"] == Decimal(100)

    def test_currency_without_threshold_gives_evidence_required(self):
        # Дано: порог задан только для USD, заявка в EUR на маленькую сумму
        match = a_match(a_valid_complaint(currency="EUR", disputed_amount=1), a_transaction(currency="EUR", amount=1))

        # Когда: оцениваем заявку
        decision = assess(match, settings_with_thresholds(USD=100))

        # Тогда: EVIDENCE_REQUIRED, в тексте — порог не задан
        assert decision.codes == ["EVIDENCE_REQUIRED"]
        assert "порога не задан" in decision.texts[0]
