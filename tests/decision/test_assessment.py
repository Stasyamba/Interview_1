"""decision/assessment.py — спека: «Этап 5. Оценка» (отзыв → проверки → вердикт → основной поток)."""
from decimal import Decimal
from types import MappingProxyType

import pytest

from dispute.decision.assessment import assess
from dispute.domain.settings import Settings
from tests.builders import complaint, match, txn


def assessed(complaint_overrides=None, txn_overrides=None, settings=Settings()):
    return assess(match(complaint(**(complaint_overrides or {})), txn(**(txn_overrides or {}))), settings)


def test_withdrawn_ends_processing_before_checks():
    """«reason = WITHDRAWN → WITHDRAWN, AUTO, конец обработки»"""
    result = assessed({"reason": "WITHDRAWN"}, {"status": "DECLINED"})
    assert (result.codes, result.verdict) == (["WITHDRAWN"], "AUTO")


# Строки таблицы проверок спеки: (правило, поля заявки, поля транзакции, все сработавшие коды)
CHECKS = [
    ("reason = FRAUD_SUSPECTED → UNCONFIRMED_FRAUD",
     {"reason": "FRAUD_SUSPECTED"}, {}, ["UNCONFIRMED_FRAUD"]),
    ("reason не из списка → UNKNOWN_REASON",
     {"reason": "OTHER"}, {}, ["UNKNOWN_REASON"]),
    ("status = DECLINED → TXN_DECLINED",
     {}, {"status": "DECLINED"}, ["TXN_DECLINED"]),
    ("status = PENDING → TXN_PENDING",
     {}, {"status": "PENDING"}, ["TXN_PENDING"]),
    ("DECLINED при ненулевых возвратах → TXN_DATA_INCONSISTENT",
     {}, {"status": "DECLINED", "refunded_amount": 10}, ["TXN_DECLINED", "TXN_DATA_INCONSISTENT"]),
    ("REFUNDED при refunded_amount = 0 → TXN_DATA_INCONSISTENT",
     {}, {"status": "REFUNDED"}, ["TXN_DATA_INCONSISTENT"]),
    ("покрытая сумма больше amount → TXN_DATA_INCONSISTENT",
     {}, {"refunded_amount": 120}, ["TXN_DATA_INCONSISTENT", "ALREADY_REFUNDED"]),
    ("значение в неверном формате → TXN_DATA_INCONSISTENT",
     {}, {"card_scheme": "AMEX"}, ["TXN_DATA_INCONSISTENT"]),
    ("disputed_amount > amount → AMOUNT_EXCEEDS_TRANSACTION",
     {"disputed_amount": 150}, {}, ["AMOUNT_EXCEEDS_TRANSACTION"]),
    ("полное покрытие, refunded_amount > 0 → ALREADY_REFUNDED",
     {}, {"status": "REFUNDED", "refunded_amount": 100}, ["ALREADY_REFUNDED"]),
    ("полное покрытие, charged_back_amount > 0 → ALREADY_CHARGED_BACK",
     {}, {"charged_back_amount": 100}, ["ALREADY_CHARGED_BACK"]),
    ("частичное покрытие, refunded_amount > 0 → PARTIAL_REFUND",
     {}, {"refunded_amount": 40}, ["PARTIAL_REFUND"]),
    ("частичное покрытие, charged_back_amount > 0 → PARTIAL_CHARGEBACK",
     {}, {"charged_back_amount": 40}, ["PARTIAL_CHARGEBACK"]),
    ("частичная заявка: disputed_amount < amount → PARTIAL_DISPUTE",
     {"disputed_amount": 40}, {}, ["PARTIAL_DISPUTE"]),
    ("покрытие не проверяется для DECLINED и PENDING",
     {"disputed_amount": 40}, {"status": "PENDING"}, ["TXN_PENDING"]),
    ("все сработавшие коды попадают в результат",
     {"reason": "FRAUD_SUSPECTED", "disputed_amount": 40}, {"refunded_amount": 30},
     ["UNCONFIRMED_FRAUD", "PARTIAL_REFUND", "PARTIAL_DISPUTE"]),
]


@pytest.mark.parametrize("complaint_overrides, txn_overrides, codes",
                         [c[1:] for c in CHECKS], ids=[c[0] for c in CHECKS])
def test_check(complaint_overrides, txn_overrides, codes):
    assert assessed(complaint_overrides, txn_overrides).codes == codes


class TestVerdict:
    """«Вердикт»: ручной код → MANUAL, только закрывающие → AUTO."""

    def test_manual_code_next_to_closing_gives_manual(self):
        result = assessed({}, {"refunded_amount": 120})
        assert "ALREADY_REFUNDED" in result.codes and result.verdict == "MANUAL"

    def test_only_closing_codes_give_auto(self):
        assert assessed({}, {"status": "REFUNDED", "refunded_amount": 100}).verdict == "AUTO"


class TestMainFlow:
    """Не сработало ничего → основной поток, вердикт MANUAL, выбор по порогу валюты заявки."""

    @pytest.mark.parametrize("amount, code", [
        (99.99, "REFUND_RECOMMENDED"),
        (100, "EVIDENCE_REQUIRED"),
        (100.01, "EVIDENCE_REQUIRED"),
    ], ids=["ниже порога → REFUND_RECOMMENDED",
            "равна порогу → EVIDENCE_REQUIRED (сравнение строгое)",
            "выше порога → EVIDENCE_REQUIRED"])
    def test_threshold(self, amount, code):
        result = assessed({"disputed_amount": amount}, {"amount": amount})
        assert (result.codes, result.verdict) == ([code], "MANUAL")
        assert result.findings[0].params["threshold"] == Decimal(100)

    def test_currency_without_threshold_is_evidence_required(self):
        usd_only = Settings(refund_thresholds=MappingProxyType({"USD": Decimal(100)}))
        result = assessed({"disputed_amount": 1}, {"amount": 1}, usd_only)
        assert result.codes == ["EVIDENCE_REQUIRED"]
        assert "порога не задан" in result.texts[0]
