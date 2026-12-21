"""Спецификация, раздел «Этапы 4–5: повтор, оценка и вердикт».

Этап 4 — decision/repeat.py; какую заявку считать первой на транзакцию, решает processor
(запоминает только однозначно сопоставленные, decision/earlier.py).
Этап 5 — decision/assessment.py: assess по шагам «отзыв → проверки → основной поток»;
вердикт по сработавшим кодам — Decision.verdict (domain/model.py) и влияние кодов в domain/reasons.py.
"""
from dataclasses import dataclass, field
from decimal import Decimal

import pytest

from dispute.decision import assessment, processor, repeat
from dispute.decision.earlier import Earlier
from dispute.domain.model import Decision, Related
from dispute.domain import reasons
from dispute.domain.settings import Settings
from tests import spec_marks as spec
from tests.builders import (
    DEFAULT_SETTINGS, a_complaint, a_match, a_transaction, a_valid_complaint, an_earlier_decision,
    earlier_complaints, no_earlier_complaints, process_complaints, settings_with_thresholds,
)

pytestmark = spec.section("Этапы 4–5: повтор, оценка и вердикт")


@spec.item("Этап 4. Повтор", implemented_by=[repeat.check, Earlier])
class TestStage4Repeat:
    """«Если более ранняя заявка уже сопоставлена с той же транзакцией, текущая заявка получает
    REPEAT_FOR_TRANSACTION, вердикт AUTO, ссылку на ту заявку и ту же транзакцию. Обработка заканчивается.»"""

    def test_first_complaint_on_transaction_goes_on(self):
        """первая заявка на транзакцию идёт дальше"""
        # Дано: заявка сопоставлена с T1, на T1 заявок раньше не было
        match = a_match(transaction=a_transaction("T1"))

        # Когда: проверяем на повтор
        result = repeat.check(match, no_earlier_complaints())

        # Тогда: идёт дальше без изменений
        assert result is match

    def test_complaint_on_already_disputed_transaction(self):
        """на транзакцию уже была заявка → REPEAT_FOR_TRANSACTION, AUTO, ссылка на первую"""
        # Дано: на T1 уже была заявка C0 (строка 7)
        first = an_earlier_decision(a_complaint(row=7, complaint_id="C0"))

        # Когда: проверяем новую заявку на T1
        decision = repeat.check(a_match(transaction=a_transaction("T1")),
                                earlier_complaints(by_transaction={"T1": first}))

        # Тогда: повтор, автоматически, со ссылкой на C0
        assert (decision.codes, decision.verdict) == (["REPEAT_FOR_TRANSACTION"], "AUTO")
        assert decision.related == Related("C0", 7)
        assert decision.texts == ["Повторная заявка на T1, первая — C0"]


@spec.item("Этап 4. Какая заявка считается первой", implemented_by=[processor.is_first_candidate, repeat.check])
class TestStage4FirstComplaint:
    """«Это правило действует, даже если первая заявка ушла на ручной разбор. Заявки, которые на этапе 3
    получили DATA_CONFLICT, AMBIGUOUS_MATCH или NO_EXACT_MATCH, первой не считаются.»"""

    def test_first_counts_even_if_it_went_to_manual_review(self):
        """первая считается, даже если ушла на ручной разбор"""
        # Дано: C1 на часть суммы T1 (ручной разбор), потом C2 на ту же сумму
        rows = (a_complaint(complaint_id="C1", disputed_amount=50),
                a_complaint(row=3, complaint_id="C2", received_time_utc="2026-10-02 00:00:00", disputed_amount=50))

        # Когда: обрабатываем файл
        decisions = process_complaints(*rows, known_transactions=(a_transaction("T1"),))

        # Тогда: C1 на ручном разборе, C2 — повтор
        assert [d.codes for d in decisions] == [["PARTIAL_DISPUTE"], ["REPEAT_FOR_TRANSACTION"]]

    def test_first_without_unambiguous_transaction_does_not_count(self):
        """заявка без однозначной транзакции (DATA_CONFLICT) первой не считается"""
        # Дано: C1 на T1 с другой картой (DATA_CONFLICT), потом корректная C2 на T1
        rows = (a_complaint(complaint_id="C1", card_token="CARD-OTHER"),
                a_complaint(row=3, complaint_id="C2", received_time_utc="2026-10-02 00:00:00"))

        # Когда: обрабатываем файл
        decisions = process_complaints(*rows, known_transactions=(a_transaction("T1"),))

        # Тогда: C2 обрабатывается как первая
        assert [d.codes for d in decisions] == [["DATA_CONFLICT"], ["EVIDENCE_REQUIRED"]]

    def test_withdrawn_complaint_does_not_count(self):
        """отозванная заявка первой не считается: держатель мог передумать"""
        # Дано: C1 на T1 отозвана, потом C2 на T1 с подозрением на мошенничество
        rows = (a_complaint(complaint_id="C1", reason="WITHDRAWN"),
                a_complaint(row=3, complaint_id="C2", received_time_utc="2026-10-02 00:00:00",
                            reason="FRAUD_SUSPECTED"))

        # Когда: обрабатываем файл
        decisions = process_complaints(*rows, known_transactions=(a_transaction("T1"),))

        # Тогда: C2 проходит обычную оценку, а следующая за ней уже была бы повтором C2
        assert [d.codes for d in decisions] == [["WITHDRAWN"], ["UNCONFIRMED_FRAUD"]]


@spec.item("Этап 4. Повтор на другую сумму", implemented_by=[repeat.check])
class TestStage4RepeatDifferentAmount:
    """«Если сумма текущей заявки отличается от суммы первой, это может быть претензия на другую часть
    платежа. Тогда заявка получает REPEAT_DIFFERENT_AMOUNT, вердикт MANUAL, с той же ссылкой на первую
    заявку и транзакцию.»"""

    def test_other_amount_goes_to_manual(self):
        """другая сумма → REPEAT_DIFFERENT_AMOUNT, MANUAL, со ссылкой на первую"""
        # Дано: на T1 уже была заявка C0 на 100 (строка 7), новая — на 50
        first = an_earlier_decision(a_complaint(row=7, complaint_id="C0", disputed_amount=100))
        match = a_match(a_valid_complaint(disputed_amount=50), a_transaction("T1"))

        # Когда: проверяем на повтор
        decision = repeat.check(match, earlier_complaints(by_transaction={"T1": first}))

        # Тогда: на ручной разбор, со ссылкой на C0 и обеими суммами в тексте
        assert (decision.codes, decision.verdict) == (["REPEAT_DIFFERENT_AMOUNT"], "MANUAL")
        assert decision.related == Related("C0", 7)
        assert decision.texts == ["Повторная заявка на T1 на другую сумму: 50.00, в первой C0 — 100.00"]

    def test_same_amount_written_differently_is_same(self):
        """100 и 100.00 — одна сумма: это обычный повтор"""
        # Дано: первая на «100.00», новая на 100
        first = an_earlier_decision(a_complaint(row=7, complaint_id="C0", disputed_amount="100.00"))

        # Когда: проверяем на повтор
        decision = repeat.check(a_match(a_valid_complaint(disputed_amount=100), a_transaction("T1")),
                                earlier_complaints(by_transaction={"T1": first}))

        # Тогда: AUTO-повтор
        assert decision.codes == ["REPEAT_FOR_TRANSACTION"]


@spec.item("Этап 5, шаг 1. Отзыв", implemented_by=[assessment.assess])
class TestStage5Withdrawn:
    """«reason = WITHDRAWN → WITHDRAWN, AUTO, конец обработки.»"""

    def test_withdrawn_is_closed_before_any_checks(self):
        """отозванная заявка закрывается до проверок"""
        # Дано: держатель отозвал заявку, а платёж к тому же отклонён
        match = a_match(a_valid_complaint(reason="WITHDRAWN"), a_transaction(status="DECLINED"))

        # Когда: оцениваем заявку
        decision = assessment.assess(match, DEFAULT_SETTINGS)

        # Тогда: только WITHDRAWN, автоматически
        assert (decision.codes, decision.verdict) == (["WITHDRAWN"], "AUTO")


@dataclass(frozen=True)
class Check:
    """Строка таблицы проверок как сценарий: Дано — поля заявки и транзакции, Тогда — коды."""
    rule: str
    complaint: dict = field(default_factory=dict)
    transaction: dict = field(default_factory=dict)
    codes: tuple[str, ...] = ()


CHECKS = [
    Check("Причина: reason = FRAUD_SUSPECTED → UNCONFIRMED_FRAUD",
          complaint={"reason": "FRAUD_SUSPECTED"}, codes=("UNCONFIRMED_FRAUD",)),
    Check("Причина: reason не из списка → UNKNOWN_REASON",
          complaint={"reason": "OTHER"}, codes=("UNKNOWN_REASON",)),
    Check("Статус: DECLINED → TXN_DECLINED",
          transaction={"status": "DECLINED"}, codes=("TXN_DECLINED",)),
    Check("Статус: PENDING → TXN_PENDING",
          transaction={"status": "PENDING"}, codes=("TXN_PENDING",)),
    Check("Целостность: значение в неверном формате → TXN_DATA_INCONSISTENT",
          transaction={"card_scheme": "AMEX"}, codes=("TXN_DATA_INCONSISTENT",)),
    Check("Целостность: DECLINED при ненулевых возвратах → TXN_DATA_INCONSISTENT",
          transaction={"status": "DECLINED", "refunded_amount": 10}, codes=("TXN_DECLINED", "TXN_DATA_INCONSISTENT")),
    Check("Целостность: REFUNDED при refunded_amount = 0 → TXN_DATA_INCONSISTENT",
          transaction={"status": "REFUNDED", "refunded_amount": 0}, codes=("TXN_DATA_INCONSISTENT",)),
    Check("Целостность: покрытая сумма больше amount → TXN_DATA_INCONSISTENT",
          transaction={"amount": 100, "refunded_amount": 120}, codes=("TXN_DATA_INCONSISTENT", "ALREADY_REFUNDED")),
    Check("Сумма: disputed_amount > amount → AMOUNT_EXCEEDS_TRANSACTION",
          complaint={"disputed_amount": 150}, transaction={"amount": 100}, codes=("AMOUNT_EXCEEDS_TRANSACTION",)),
    Check("Полное покрытие возвратом → ALREADY_REFUNDED",
          transaction={"status": "REFUNDED", "amount": 100, "refunded_amount": 100}, codes=("ALREADY_REFUNDED",)),
    Check("Полное покрытие чарджбэком → ALREADY_CHARGED_BACK",
          transaction={"amount": 100, "charged_back_amount": 100}, codes=("ALREADY_CHARGED_BACK",)),
    Check("Частичное покрытие возвратом → PARTIAL_REFUND",
          transaction={"amount": 100, "refunded_amount": 40}, codes=("PARTIAL_REFUND",)),
    Check("Частичное покрытие чарджбэком → PARTIAL_CHARGEBACK",
          transaction={"amount": 100, "charged_back_amount": 40}, codes=("PARTIAL_CHARGEBACK",)),
    Check("Частичная заявка: disputed_amount < amount → PARTIAL_DISPUTE",
          complaint={"disputed_amount": 40}, transaction={"amount": 100}, codes=("PARTIAL_DISPUTE",)),
    Check("Покрытие и частичная заявка не проверяются для DECLINED и PENDING",
          complaint={"disputed_amount": 40}, transaction={"status": "PENDING"}, codes=("TXN_PENDING",)),
    Check("Выполняются все сразу, в результат попадают все сработавшие коды",
          complaint={"reason": "FRAUD_SUSPECTED", "disputed_amount": 40},
          transaction={"amount": 100, "refunded_amount": 30},
          codes=("UNCONFIRMED_FRAUD", "PARTIAL_REFUND", "PARTIAL_DISPUTE")),
]


@spec.item("Этап 5, шаг 2. Проверки",
           implemented_by=[assessment.check_reason, assessment.check_transaction, assessment.check_status,
                           assessment.check_integrity, assessment.check_amounts])
@pytest.mark.parametrize("check", CHECKS, ids=[c.rule for c in CHECKS])
def test_stage_5_check(check):
    """строка таблицы проверок"""
    # Дано: заявка и транзакция из строки таблицы
    match = a_match(a_valid_complaint(**check.complaint), a_transaction(**check.transaction))

    # Когда: оцениваем заявку
    decision = assessment.assess(match, DEFAULT_SETTINGS)

    # Тогда: сработали ровно эти коды
    assert decision.codes == list(check.codes)


@spec.item("Этап 5, шаг 3. Вердикт", implemented_by=[Decision.verdict.fget, reasons])
class TestStage5Verdict:
    """«Сработал хотя бы один ручной код → MANUAL. В результат идут все сработавшие коды, закрывающие тоже.
    Сработали только закрывающие коды → AUTO.»"""

    def test_manual_code_wins_and_closing_one_is_kept(self):
        """ручной код рядом с закрывающим → MANUAL, в результате оба"""
        # Дано: возврат больше суммы платежа — ALREADY_REFUNDED (закрывающий) и TXN_DATA_INCONSISTENT (ручной)
        match = a_match(transaction=a_transaction(amount=100, refunded_amount=120))

        # Когда: оцениваем заявку
        decision = assessment.assess(match, DEFAULT_SETTINGS)

        # Тогда: ручной разбор, оба кода
        assert decision.verdict == "MANUAL"
        assert decision.codes == ["TXN_DATA_INCONSISTENT", "ALREADY_REFUNDED"]

    def test_only_closing_codes_give_auto(self):
        """только закрывающие коды → AUTO"""
        # Дано: деньги уже полностью возвращены
        match = a_match(transaction=a_transaction(status="REFUNDED", amount=100, refunded_amount=100))

        # Когда: оцениваем заявку
        decision = assessment.assess(match, DEFAULT_SETTINGS)

        # Тогда: закрывается автоматически
        assert (decision.codes, decision.verdict) == (["ALREADY_REFUNDED"], "AUTO")


@spec.item("Этап 5, шаг 3. Основной поток", implemented_by=[assessment.main_flow, Settings])
class TestStage5MainFlow:
    """«Не сработало ничего → основной поток, вердикт MANUAL. Если disputed_amount меньше порога для
    валюты заявки — REFUND_RECOMMENDED. Иначе — EVIDENCE_REQUIRED. Если для валюты порог не задан —
    EVIDENCE_REQUIRED.» Из «Параметров»: «Сравнение строгое: сумма, равная порогу, даёт EVIDENCE_REQUIRED.»"""

    @pytest.mark.parametrize("amount, expected_code", [
        (99.99, "REFUND_RECOMMENDED"),
        (100, "EVIDENCE_REQUIRED"),
        (100.01, "EVIDENCE_REQUIRED"),
    ], ids=["ниже порога", "равна порогу", "выше порога"])
    def test_threshold_of_complaint_currency(self, amount, expected_code):
        """сумма относительно порога валюты заявки → REFUND_RECOMMENDED или EVIDENCE_REQUIRED"""
        # Дано: порог EUR 100, заявка на всю сумму платежа — проверкам не за что зацепиться
        match = a_match(a_valid_complaint(currency="EUR", disputed_amount=amount),
                        a_transaction(currency="EUR", amount=amount))

        # Когда: оцениваем заявку
        decision = assessment.assess(match, settings_with_thresholds(EUR=100))

        # Тогда: код основного потока, ручной разбор, применённый порог записан
        assert (decision.codes, decision.verdict) == ([expected_code], "MANUAL")
        assert decision.findings[0].params["threshold"] == Decimal(100)

    def test_currency_without_threshold(self):
        """порог для валюты не задан → EVIDENCE_REQUIRED"""
        # Дано: порог задан только для USD, заявка в EUR на маленькую сумму
        match = a_match(a_valid_complaint(currency="EUR", disputed_amount=1), a_transaction(currency="EUR", amount=1))

        # Когда: оцениваем заявку
        decision = assessment.assess(match, settings_with_thresholds(USD=100))

        # Тогда: EVIDENCE_REQUIRED, в тексте сказано, что порога нет
        assert decision.codes == ["EVIDENCE_REQUIRED"]
        assert "порога не задан" in decision.texts[0]

