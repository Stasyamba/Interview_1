"""Модуль decision/dedup.py.

Спека: «Этап 2. Дедупликация» — повторная строка с тем же complaint_id.
"""
from dispute.decision.dedup import check
from dispute.domain.model import Related
from tests.builders import (
    a_complaint, a_transaction, a_valid_complaint, an_earlier_decision, earlier_complaints, links_of,
    no_earlier_complaints, param_of,
)


def test_first_row_with_complaint_id_goes_on():
    # Дано: заявка C1, раньше такой не было
    complaint = a_valid_complaint(complaint_id="C1")

    # Когда: проверяем на копии
    result = check(complaint, no_earlier_complaints())

    # Тогда: заявка идёт дальше без изменений
    assert result is complaint


def test_full_copy_gives_duplicate_message():
    # Дано: строка 5 с C1 уже обработана; текущая заявка совпадает с ней во всех полях
    first = an_earlier_decision(a_complaint(row=5, complaint_id="C1"))
    complaint = a_valid_complaint(complaint_id="C1")

    # Когда: проверяем на копии
    decision = check(complaint, earlier_complaints({"C1": first}))

    # Тогда: DUPLICATE_MESSAGE, закрывается автоматически
    assert (decision.codes, decision.verdict) == (["DUPLICATE_MESSAGE"], "AUTO")


def test_same_id_with_other_fields_gives_complaint_id_conflict():
    # Дано: строка 5 с C1 уже обработана; у текущей другие сумма и примечание
    first = an_earlier_decision(a_complaint(row=5, complaint_id="C1"))
    complaint = a_valid_complaint(complaint_id="C1", disputed_amount=50, notes="другое")

    # Когда: проверяем на копии
    decision = check(complaint, earlier_complaints({"C1": first}))

    # Тогда: COMPLAINT_ID_CONFLICT на ручной разбор, отличающиеся поля перечислены
    assert (decision.codes, decision.verdict) == (["COMPLAINT_ID_CONFLICT"], "MANUAL")
    assert param_of(decision, "fields") == "disputed_amount, notes"


def test_copy_refers_to_first_row_and_its_transactions():
    """«Что прикладывается: ссылка на первую строку, её связанные транзакции»"""
    # Дано: к первой строке (5) была привязана T1
    first = an_earlier_decision(a_complaint(row=5, complaint_id="C1"), linked=(a_transaction("T1"),))

    # Когда: приходит её копия
    decision = check(a_valid_complaint(complaint_id="C1"), earlier_complaints({"C1": first}))

    # Тогда: копия ссылается на строку 5 и получает её T1
    assert decision.related == Related("C1", 5)
    assert links_of(decision) == [("REFERENCED_BY_ID", "T1")]


def test_fields_are_compared_after_normalization():
    """«Сравнение значений»: пробелы обрезаются, валюта в верхнем регистре, суммы до 2 знаков."""
    # Дано: копия отличается только пробелами, регистром валюты и третьим знаком суммы
    first = an_earlier_decision(a_complaint(row=5, complaint_id="C1"))
    complaint = a_valid_complaint(complaint_id="C1", currency=" eur ", merchant_name="Shop  ",
                                  disputed_amount=100.001)

    # Когда: проверяем на копии
    decision = check(complaint, earlier_complaints({"C1": first}))

    # Тогда: это полная копия
    assert decision.codes == ["DUPLICATE_MESSAGE"]
