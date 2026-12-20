"""decision/processor.py — спека: «Общие правила обработки» (порядок, этапы, «более ранняя заявка»)."""
import dataclasses

import pytest

from tests.builders import complaint_row, decide, txn


def test_every_input_row_gives_exactly_one_result_in_file_order():
    rows = [complaint_row(row=2, complaint_id="C2", received_time_utc="2026-10-03 00:00:00"),
            complaint_row(row=3, complaint_id="C1", received_time_utc="2026-10-01 00:00:00"),
            complaint_row(row=4, complaint_id="", currency="")]
    assert [d.source.row for d in decide(*rows, txns=(txn(),))] == [2, 3, 4]


class TestProcessingOrder:
    """«По возрастанию received_time_utc, затем complaint_id, затем номер строки.»"""

    def test_earlier_by_time_wins_regardless_of_file_order(self):
        later = complaint_row(row=2, received_time_utc="2026-10-02 00:00:00", notes="a")
        earlier = complaint_row(row=3, received_time_utc="2026-10-01 00:00:00")
        assert [d.codes for d in decide(later, earlier, txns=(txn(),))] == \
            [["COMPLAINT_ID_CONFLICT"], ["EVIDENCE_REQUIRED"]]

    def test_equal_time_is_ordered_by_complaint_id(self):
        b = complaint_row(row=2, complaint_id="B")
        a = complaint_row(row=3, complaint_id="A")
        assert [d.codes for d in decide(b, a, txns=(txn(),))] == [["REPEAT_FOR_TRANSACTION"], ["EVIDENCE_REQUIRED"]]

    def test_equal_time_and_id_is_ordered_by_row(self):
        assert [d.codes for d in decide(complaint_row(row=2), complaint_row(row=3), txns=(txn(),))] == \
            [["EVIDENCE_REQUIRED"], ["DUPLICATE_MESSAGE"]]


def test_copies_are_compared_with_the_first_row_not_the_previous_one():
    """Этап 2: «Более ранняя строка с тем же complaint_id» — первая в порядке обработки."""
    first, changed, copy_of_first = complaint_row(row=2), complaint_row(row=3, notes="x"), complaint_row(row=4)
    decisions = decide(first, changed, copy_of_first, txns=(txn(),))
    assert [d.codes for d in decisions[1:]] == [["COMPLAINT_ID_CONFLICT"], ["DUPLICATE_MESSAGE"]]
    assert decisions[2].related.row == 2


class TestFirstComplaintForRepeat:
    """Этап 4: что считается «более ранней заявкой» на транзакцию."""

    SECOND = complaint_row(row=3, complaint_id="C2", received_time_utc="2026-10-02 00:00:00")

    def test_first_counts_even_if_it_went_to_manual(self):
        first = complaint_row(complaint_id="C1", disputed_amount=50)          # PARTIAL_DISPUTE
        assert decide(first, self.SECOND, txns=(txn(),))[1].codes == ["REPEAT_FOR_TRANSACTION"]

    def test_first_without_unambiguous_transaction_does_not_count(self):
        first = complaint_row(complaint_id="C1", card_token="CARD-OTHER")     # DATA_CONFLICT
        assert decide(first, self.SECOND, txns=(txn(),))[1].codes == ["EVIDENCE_REQUIRED"]


def test_stage_that_decides_ends_processing():
    """Невалидная строка не доходит до сопоставления: никаких кодов кроме INVALID_INPUT."""
    [d] = decide(complaint_row(currency="", card_token="CARD-OTHER"), txns=(txn(),))
    assert d.codes == ["INVALID_INPUT"]


def test_results_are_immutable():
    [d] = decide(complaint_row(), txns=(txn(),))
    with pytest.raises(dataclasses.FrozenInstanceError):
        d.findings = ()
    with pytest.raises(TypeError):
        d.source.values["complaint_id"] = "X"
