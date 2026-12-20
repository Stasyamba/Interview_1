"""decision/matching.py — спека: «Этап 3: сопоставление с транзакцией» и «Сравнение значений»."""
import pytest

from dispute.decision.matching import find
from dispute.domain.model import Decision, Match
from tests.builders import complaint, repo, txn


def links(result) -> list[tuple[str, str]]:
    return [(link.role.value, link.transaction.label) for link in result.links]


def conflict_fields(result) -> str:
    assert isinstance(result, Decision) and result.codes == ["DATA_CONFLICT"], result
    return result.findings[0].params["fields"]


class TestByTransactionId:
    """3.1. По transaction_id."""

    def test_found_and_consistent_is_matched(self):
        result = find(complaint(), repo(txn()))
        assert isinstance(result, Match) and result.method == "TRANSACTION_ID"
        assert links(result) == [("REFERENCED_BY_ID", "T1")]

    @pytest.mark.parametrize("field, complaint_value", [
        ("acquirer_reference", "ARN-OTHER"),
        ("card_token", "CARD-OTHER"),
        ("merchant_name", "Other shop"),
        ("purchase_date_utc", "2026-09-29"),
        ("currency", "USD"),
    ])
    def test_any_conflicting_field_is_data_conflict(self, field, complaint_value):
        assert conflict_fields(find(complaint(**{field: complaint_value}), repo(txn()))).startswith(field)

    def test_arn_pointing_to_another_transaction_is_attached_too(self):
        other = txn(row=3, transaction_id="T2", acquirer_reference="ARN2")
        result = find(complaint(acquirer_reference="ARN2"), repo(txn(), other))
        assert links(result) == [("REFERENCED_BY_ID", "T1"), ("REFERENCED_BY_ARN", "T2")]
        assert conflict_fields(result).startswith("acquirer_reference")

    def test_amount_is_not_part_of_matching(self):
        """«Сумма на этапах 3.1 и 3.2 не участвует в сопоставлении, её проверяет этап 5.»"""
        assert isinstance(find(complaint(disputed_amount=150), repo(txn())), Match)


class TestByArn:
    """3.2. По acquirer_reference — если transaction_id пуст или не найден."""

    def test_single_consistent_is_matched(self):
        result = find(complaint(transaction_id=None), repo(txn()))
        assert isinstance(result, Match) and result.method == "ARN"
        assert links(result) == [("REFERENCED_BY_ARN", "T1")]

    def test_filled_but_unknown_transaction_id_is_data_conflict(self):
        result = find(complaint(transaction_id="T-UNKNOWN"), repo(txn()))
        assert conflict_fields(result) == "transaction_id (T-UNKNOWN не найден)"
        assert links(result) == [("REFERENCED_BY_ARN", "T1")]

    def test_several_transactions_with_arn_is_ambiguous(self):
        result = find(complaint(transaction_id=None), repo(txn(), txn(row=3, transaction_id="T2")))
        assert result.codes == ["AMBIGUOUS_MATCH"]
        assert links(result) == [("CANDIDATE", "T1"), ("CANDIDATE", "T2")]

    def test_conflicting_field_is_data_conflict(self):
        assert conflict_fields(find(complaint(transaction_id=None, currency="USD"), repo(txn()))).startswith("currency")


class TestByAttributes:
    """3.3. По атрибутам — карта, мерчант, дата, валюта и сумма; строки таблицы спеки."""

    NO_REFS = dict(transaction_id=None, acquirer_reference=None)

    def test_one_exact_match_without_unresolved_refs_is_matched(self):
        result = find(complaint(**self.NO_REFS), repo(txn()))
        assert isinstance(result, Match) and result.method == "ATTRIBUTES"
        assert links(result) == [("MATCHED_BY_ATTRIBUTES", "T1")]

    def test_one_exact_match_but_unknown_id_is_data_conflict(self):
        result = find(complaint(transaction_id="T-UNKNOWN", acquirer_reference=None), repo(txn()))
        assert conflict_fields(result) == "transaction_id (T-UNKNOWN не найден)"
        assert links(result) == [("CANDIDATE", "T1")]

    def test_several_exact_matches_is_ambiguous(self):
        result = find(complaint(**self.NO_REFS), repo(txn(), txn(row=3, transaction_id="T2")))
        assert (result.codes, result.verdict) == (["AMBIGUOUS_MATCH"], "MANUAL")

    def test_same_card_and_merchant_without_exact_match_is_no_exact_match(self):
        result = find(complaint(**self.NO_REFS, disputed_amount=50), repo(txn()))
        assert (result.codes, result.verdict) == (["NO_EXACT_MATCH"], "MANUAL")
        assert links(result) == [("CANDIDATE", "T1")]

    def test_nothing_for_card_at_merchant_is_txn_not_found(self):
        result = find(complaint(**self.NO_REFS, card_token="CARD-OTHER"), repo(txn()))
        assert (result.codes, result.verdict, result.links) == (["TXN_NOT_FOUND"], "AUTO", ())

    def test_same_amount_date_merchant_but_other_card_is_not_counted(self):
        """«Совпадение только по сумме, дате и мерчанту при другой карте не учитывается.»"""
        result = find(complaint(**self.NO_REFS), repo(txn(card_token="CARD-OTHER")))
        assert result.codes == ["TXN_NOT_FOUND"]

    def test_corrupt_transaction_is_never_an_exact_match(self):
        result = find(complaint(**self.NO_REFS), repo(txn(status="UNKNOWN_STATUS")))
        assert result.codes == ["NO_EXACT_MATCH"]


class TestValueComparison:
    """«Сравнение значений»."""

    def test_merchant_name_is_case_insensitive(self):
        assert isinstance(find(complaint(merchant_name="SHOP"), repo(txn(merchant_name="shop"))), Match)

    def test_card_token_is_case_sensitive(self):
        assert conflict_fields(find(complaint(card_token="card"), repo(txn()))).startswith("card_token")

    def test_empty_field_in_complaint_is_not_a_conflict(self):
        """«Пустое поле в заявке не считается расхождением.»"""
        assert isinstance(find(complaint(acquirer_reference=None), repo(txn())), Match)
