"""decision/repeat.py — спека: «Этап 4. Повтор»."""
from dispute.decision.repeat import check
from dispute.domain.model import Decision, Related
from dispute.domain.reasons import Code, Finding
from tests.builders import complaint_row, earlier, match


def test_first_complaint_on_transaction_passes_on():
    m = match()
    assert check(m, earlier()) is m


def test_earlier_complaint_on_same_transaction_is_repeat():
    first = Decision(complaint_row(row=7, complaint_id="C0"), (Finding.of(Code.PARTIAL_DISPUTE),))
    result = check(match(), earlier(by_transaction={"T1": first}))
    assert (result.codes, result.verdict) == (["REPEAT_FOR_TRANSACTION"], "AUTO")
    assert result.related == Related("C0", 7)
    assert result.texts == ["Повторная заявка на T1, первая — C0"]
