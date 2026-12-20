"""Модуль decision/repeat.py.

Спека: «Этап 4. Повтор» — более ранняя заявка уже сопоставлена с той же транзакцией.
"""
from dispute.domain.model import Related
from dispute.domain.reasons import Code
from dispute.decision.repeat import check
from tests.builders import (
    a_complaint, a_match, a_transaction, an_earlier_decision, earlier_complaints, no_earlier_complaints,
)


def test_first_complaint_on_transaction_goes_on():
    # Дано: заявка сопоставлена с T1, на T1 заявок раньше не было
    match = a_match(transaction=a_transaction("T1"))

    # Когда: проверяем на повтор
    result = check(match, no_earlier_complaints())

    # Тогда: идёт дальше без изменений
    assert result is match


def test_complaint_on_already_disputed_transaction_is_repeat():
    # Дано: на T1 уже была заявка C0 (строка 7), она на ручном разборе
    first = an_earlier_decision(a_complaint(row=7, complaint_id="C0"), code=Code.PARTIAL_DISPUTE)

    # Когда: проверяем новую заявку на T1
    decision = check(a_match(transaction=a_transaction("T1")), earlier_complaints(by_transaction={"T1": first}))

    # Тогда: REPEAT_FOR_TRANSACTION, автоматически, со ссылкой на C0
    assert (decision.codes, decision.verdict) == (["REPEAT_FOR_TRANSACTION"], "AUTO")
    assert decision.related == Related("C0", 7)
    assert decision.texts == ["Повторная заявка на T1, первая — C0"]
