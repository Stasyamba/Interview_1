"""Модуль decision/processor.py.

Спека: «Общие правила обработки» — пять этапов с ранним выходом, порядок обработки,
что считается «более ранней заявкой».
"""
import dataclasses

import pytest

from tests.builders import a_complaint, a_transaction, process_complaints


def test_every_row_gives_one_result_in_file_order():
    """«Каждая строка файла заявок даёт ровно одну строку результата… В результате строки идут в порядке входного файла.»"""
    # Дано: три строки — поздняя, ранняя и невалидная
    rows = (a_complaint(row=2, complaint_id="C2", received_time_utc="2026-10-03 00:00:00"),
            a_complaint(row=3, complaint_id="C1", received_time_utc="2026-10-01 00:00:00"),
            a_complaint(row=4, complaint_id="", currency=""))

    # Когда: обрабатываем файл
    decisions = process_complaints(*rows, known_transactions=(a_transaction("T1"),))

    # Тогда: по одному решению на строку, в порядке файла
    assert [d.source.row for d in decisions] == [2, 3, 4]


def test_stage_that_decides_ends_processing():
    # Дано: невалидная заявка, которая к тому же не сопоставилась бы (другая карта)
    row = a_complaint(currency="", card_token="CARD-OTHER")

    # Когда: обрабатываем
    [decision] = process_complaints(row, known_transactions=(a_transaction("T1"),))

    # Тогда: только INVALID_INPUT — до сопоставления дело не дошло
    assert decision.codes == ["INVALID_INPUT"]


class TestProcessingOrder:
    """«По возрастанию received_time_utc. При равном времени — complaint_id, затем номер строки.»"""

    def test_earlier_by_time_is_first_regardless_of_file_order(self):
        # Дано: в файле сначала поздняя строка, потом ранняя; complaint_id одинаковый, поля разные
        later = a_complaint(row=2, received_time_utc="2026-10-02 00:00:00", notes="a")
        earlier = a_complaint(row=3, received_time_utc="2026-10-01 00:00:00")

        # Когда: обрабатываем файл
        decisions = process_complaints(later, earlier, known_transactions=(a_transaction("T1"),))

        # Тогда: первой считается ранняя по времени, поздняя — конфликт номера
        assert [d.codes for d in decisions] == [["COMPLAINT_ID_CONFLICT"], ["EVIDENCE_REQUIRED"]]

    def test_equal_time_is_ordered_by_complaint_id(self):
        # Дано: B и A пришли одновременно на одну транзакцию, B выше в файле
        b, a = a_complaint(row=2, complaint_id="B"), a_complaint(row=3, complaint_id="A")

        # Когда: обрабатываем файл
        decisions = process_complaints(b, a, known_transactions=(a_transaction("T1"),))

        # Тогда: первой считается A, B — повтор
        assert [d.codes for d in decisions] == [["REPEAT_FOR_TRANSACTION"], ["EVIDENCE_REQUIRED"]]

    def test_equal_time_and_id_is_ordered_by_row(self):
        # Дано: две одинаковые строки
        rows = (a_complaint(row=2), a_complaint(row=3))

        # Когда: обрабатываем файл
        decisions = process_complaints(*rows, known_transactions=(a_transaction("T1"),))

        # Тогда: вторая по файлу — копия
        assert [d.codes for d in decisions] == [["EVIDENCE_REQUIRED"], ["DUPLICATE_MESSAGE"]]


def test_copies_are_compared_with_the_first_row_not_the_previous_one():
    """Этап 2: «более ранняя строка с тем же complaint_id» — первая, а не предыдущая."""
    # Дано: первая строка, изменённая и снова точная копия первой
    rows = (a_complaint(row=2), a_complaint(row=3, notes="x"), a_complaint(row=4))

    # Когда: обрабатываем файл
    decisions = process_complaints(*rows, known_transactions=(a_transaction("T1"),))

    # Тогда: изменённая — конфликт, копия первой — дубль со ссылкой на строку 2
    assert [d.codes for d in decisions[1:]] == [["COMPLAINT_ID_CONFLICT"], ["DUPLICATE_MESSAGE"]]
    assert decisions[2].related.row == 2


class TestFirstComplaintForRepeat:
    """Этап 4: какая заявка считается первой на транзакцию."""

    def test_first_counts_even_if_it_went_to_manual_review(self):
        """«Это правило действует, даже если первая заявка ушла на ручной разбор.»"""
        # Дано: C1 на часть суммы T1 (ручной разбор), потом C2 на T1
        rows = (a_complaint(complaint_id="C1", disputed_amount=50),
                a_complaint(row=3, complaint_id="C2", received_time_utc="2026-10-02 00:00:00"))

        # Когда: обрабатываем файл
        decisions = process_complaints(*rows, known_transactions=(a_transaction("T1"),))

        # Тогда: C2 — повтор
        assert decisions[1].codes == ["REPEAT_FOR_TRANSACTION"]

    def test_first_without_unambiguous_transaction_does_not_count(self):
        """«Заявки, которые на этапе 3 получили DATA_CONFLICT… первой не считаются.»"""
        # Дано: C1 на T1 с другой картой (DATA_CONFLICT), потом корректная C2 на T1
        rows = (a_complaint(complaint_id="C1", card_token="CARD-OTHER"),
                a_complaint(row=3, complaint_id="C2", received_time_utc="2026-10-02 00:00:00"))

        # Когда: обрабатываем файл
        decisions = process_complaints(*rows, known_transactions=(a_transaction("T1"),))

        # Тогда: C2 обрабатывается как первая
        assert decisions[1].codes == ["EVIDENCE_REQUIRED"]


def test_decisions_cannot_be_changed():
    # Дано: готовое решение
    [decision] = process_complaints(a_complaint(), known_transactions=(a_transaction("T1"),))

    # Когда / Тогда: ни поля решения, ни исходную строку изменить нельзя
    with pytest.raises(dataclasses.FrozenInstanceError):
        decision.findings = ()
    with pytest.raises(TypeError):
        decision.source.values["complaint_id"] = "X"
