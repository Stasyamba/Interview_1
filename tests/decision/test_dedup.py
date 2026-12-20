"""decision/dedup.py — спека: «Этап 2. Дедупликация»."""
from dispute.decision.dedup import check
from dispute.domain.model import Decision, Link, LinkRole, Related
from dispute.domain.reasons import Code, Finding
from tests.builders import complaint, complaint_row, earlier, txn


def first_decision(**overrides) -> Decision:
    """Решение по более ранней строке с тем же complaint_id (строка 5, привязана T1)."""
    return Decision(complaint_row(row=5, **overrides), (Finding.of(Code.EVIDENCE_REQUIRED),),
                    links=(Link(LinkRole.REFERENCED_BY_ID, txn()),))


def test_first_row_with_complaint_id_passes_on():
    c = complaint()
    assert check(c, earlier()) is c


def test_identical_earlier_row_is_duplicate_message():
    result = check(complaint(), earlier({"C1": first_decision()}))
    assert (result.codes, result.verdict) == (["DUPLICATE_MESSAGE"], "AUTO")


def test_differing_earlier_row_is_complaint_id_conflict_with_fields():
    result = check(complaint(notes="другое", disputed_amount=50), earlier({"C1": first_decision()}))
    assert (result.codes, result.verdict) == (["COMPLAINT_ID_CONFLICT"], "MANUAL")
    assert result.findings[0].params["fields"] == "disputed_amount, notes"


def test_copy_gets_link_to_first_row_and_its_transactions():
    """«Что прикладывается: ссылка на первую строку, её связанные транзакции»"""
    result = check(complaint(), earlier({"C1": first_decision()}))
    assert result.related == Related("C1", 5)
    assert [link.transaction.label for link in result.links] == ["T1"]


def test_values_are_compared_after_normalization():
    """«Сравнение значений»: пробелы по краям обрезаются, валюта — в верхнем регистре, суммы до 2 знаков."""
    result = check(complaint(currency=" eur ", merchant_name="Shop  ", disputed_amount=100.001),
                   earlier({"C1": first_decision()}))
    assert result.codes == ["DUPLICATE_MESSAGE"]
