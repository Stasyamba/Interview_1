"""Модуль decision/matching.py.

Спека: «Этап 3: сопоставление с транзакцией» (3.1 → 3.2 → 3.3) и «Сравнение значений».
"""
import pytest

from dispute.decision.matching import find
from dispute.domain.model import Match
from tests.builders import (
    WITHOUT_REFERENCES, a_transaction, a_valid_complaint, links_of, param_of, transactions,
)


class TestByTransactionId:
    """3.1. По transaction_id — если поле заполнено и такая транзакция есть."""

    def test_found_and_consistent_is_matched(self):
        # Дано: заявка ссылается на T1, все поля совпадают
        complaint = a_valid_complaint(transaction_id="T1")

        # Когда: ищем транзакцию
        result = find(complaint, transactions(a_transaction("T1")))

        # Тогда: сопоставлено по ID
        assert isinstance(result, Match) and result.method == "TRANSACTION_ID"
        assert links_of(result) == [("REFERENCED_BY_ID", "T1")]

    @pytest.mark.parametrize("field, value_in_complaint", [
        ("acquirer_reference", "ARN-OTHER"),
        ("card_token", "CARD-OTHER"),
        ("merchant_name", "Other shop"),
        ("purchase_date_utc", "2026-09-29"),
        ("currency", "USD"),
    ])
    def test_any_conflicting_field_gives_data_conflict(self, field, value_in_complaint):
        # Дано: заявка на T1, но одно поле расходится с транзакцией
        complaint = a_valid_complaint(transaction_id="T1", **{field: value_in_complaint})

        # Когда: ищем транзакцию
        decision = find(complaint, transactions(a_transaction("T1")))

        # Тогда: DATA_CONFLICT с этим полем
        assert decision.codes == ["DATA_CONFLICT"]
        assert param_of(decision, "fields").startswith(field)

    def test_arn_of_another_transaction_is_attached_too(self):
        """«Если acquirer_reference указывает на другую существующую транзакцию, она тоже привязывается.»"""
        # Дано: ID указывает на T1, а ARN — на T2
        db = transactions(a_transaction("T1", acquirer_reference="ARN1"),
                          a_transaction("T2", acquirer_reference="ARN2"))
        complaint = a_valid_complaint(transaction_id="T1", acquirer_reference="ARN2")

        # Когда: ищем транзакцию
        decision = find(complaint, db)

        # Тогда: обе привязаны, ARN расходится с T1 → DATA_CONFLICT
        assert links_of(decision) == [("REFERENCED_BY_ID", "T1"), ("REFERENCED_BY_ARN", "T2")]
        assert param_of(decision, "fields").startswith("acquirer_reference")

    def test_amount_is_not_compared_here(self):
        """«Сумма на этапах 3.1 и 3.2 не участвует в сопоставлении, её проверяет этап 5.»"""
        # Дано: сумма заявки больше суммы платежа
        complaint = a_valid_complaint(transaction_id="T1", disputed_amount=150)

        # Когда: ищем транзакцию
        result = find(complaint, transactions(a_transaction("T1", amount=100)))

        # Тогда: всё равно сопоставлено
        assert isinstance(result, Match)


class TestByArn:
    """3.2. По acquirer_reference — если transaction_id пуст или не найден, а ARN найден."""

    def test_single_consistent_transaction_is_matched(self):
        # Дано: заявка без ID, ARN1 есть у одной транзакции
        complaint = a_valid_complaint(transaction_id=None, acquirer_reference="ARN1")

        # Когда: ищем транзакцию
        result = find(complaint, transactions(a_transaction("T1", acquirer_reference="ARN1")))

        # Тогда: сопоставлено по ARN
        assert isinstance(result, Match) and result.method == "ARN"
        assert links_of(result) == [("REFERENCED_BY_ARN", "T1")]

    def test_unknown_transaction_id_gives_data_conflict(self):
        # Дано: заявка ссылается на несуществующий ID, ARN при этом найден
        complaint = a_valid_complaint(transaction_id="T-UNKNOWN", acquirer_reference="ARN1")

        # Когда: ищем транзакцию
        decision = find(complaint, transactions(a_transaction("T1", acquirer_reference="ARN1")))

        # Тогда: DATA_CONFLICT по transaction_id, найденная по ARN приложена
        assert param_of(decision, "fields") == "transaction_id (T-UNKNOWN не найден)"
        assert links_of(decision) == [("REFERENCED_BY_ARN", "T1")]

    def test_several_transactions_with_arn_give_ambiguous_match(self):
        # Дано: у T1 и T2 одинаковый ARN1, в заявке нет ID
        db = transactions(a_transaction("T1", acquirer_reference="ARN1"),
                          a_transaction("T2", acquirer_reference="ARN1"))
        complaint = a_valid_complaint(transaction_id=None, acquirer_reference="ARN1")

        # Когда: ищем транзакцию
        decision = find(complaint, db)

        # Тогда: AMBIGUOUS_MATCH, обе — кандидаты
        assert decision.codes == ["AMBIGUOUS_MATCH"]
        assert links_of(decision) == [("CANDIDATE", "T1"), ("CANDIDATE", "T2")]

    def test_conflicting_field_gives_data_conflict(self):
        # Дано: найдена по ARN, но валюта другая
        complaint = a_valid_complaint(transaction_id=None, acquirer_reference="ARN1", currency="USD")

        # Когда: ищем транзакцию
        decision = find(complaint, transactions(a_transaction("T1", acquirer_reference="ARN1", currency="EUR")))

        # Тогда: DATA_CONFLICT по валюте
        assert param_of(decision, "fields").startswith("currency")


class TestByAttributes:
    """3.3. По атрибутам: карта, мерчант, дата, валюта и сумма. Строки таблицы «Результат поиска»."""

    def test_one_exact_match_is_matched(self):
        # Дано: в заявке нет ни ID, ни ARN; T1 совпадает по всем пяти полям
        complaint = a_valid_complaint(**WITHOUT_REFERENCES)

        # Когда: ищем транзакцию
        result = find(complaint, transactions(a_transaction("T1")))

        # Тогда: сопоставлено по атрибутам
        assert isinstance(result, Match) and result.method == "ATTRIBUTES"
        assert links_of(result) == [("MATCHED_BY_ATTRIBUTES", "T1")]

    def test_one_exact_match_but_unknown_id_gives_data_conflict(self):
        # Дано: заполненный transaction_id не найден, но по атрибутам T1 подходит
        complaint = a_valid_complaint(transaction_id="T-UNKNOWN", acquirer_reference=None)

        # Когда: ищем транзакцию
        decision = find(complaint, transactions(a_transaction("T1")))

        # Тогда: DATA_CONFLICT, T1 — кандидат
        assert param_of(decision, "fields") == "transaction_id (T-UNKNOWN не найден)"
        assert links_of(decision) == [("CANDIDATE", "T1")]

    def test_several_exact_matches_give_ambiguous_match(self):
        # Дано: две одинаковые транзакции
        complaint = a_valid_complaint(**WITHOUT_REFERENCES)

        # Когда: ищем транзакцию
        decision = find(complaint, transactions(a_transaction("T1"), a_transaction("T2")))

        # Тогда: AMBIGUOUS_MATCH на ручной разбор
        assert (decision.codes, decision.verdict) == (["AMBIGUOUS_MATCH"], "MANUAL")

    def test_same_card_and_merchant_without_exact_match_gives_no_exact_match(self):
        # Дано: у карты в этом магазине есть T1, но на другую сумму
        complaint = a_valid_complaint(**WITHOUT_REFERENCES, disputed_amount=50)

        # Когда: ищем транзакцию
        decision = find(complaint, transactions(a_transaction("T1", amount=100)))

        # Тогда: NO_EXACT_MATCH, T1 — кандидат
        assert (decision.codes, decision.verdict) == (["NO_EXACT_MATCH"], "MANUAL")
        assert links_of(decision) == [("CANDIDATE", "T1")]

    def test_no_transactions_of_card_at_merchant_gives_txn_not_found(self):
        # Дано: у этой карты в магазине нет транзакций
        complaint = a_valid_complaint(**WITHOUT_REFERENCES, card_token="CARD-OTHER")

        # Когда: ищем транзакцию
        decision = find(complaint, transactions(a_transaction("T1", card_token="CARD")))

        # Тогда: TXN_NOT_FOUND, закрывается автоматически, ничего не привязано
        assert (decision.codes, decision.verdict, links_of(decision)) == (["TXN_NOT_FOUND"], "AUTO", [])

    def test_other_card_is_not_a_match_even_if_everything_else_is(self):
        """«Совпадение только по сумме, дате и мерчанту при другой карте не учитывается.»"""
        # Дано: T1 совпадает по сумме, дате и мерчанту, но карта другая
        complaint = a_valid_complaint(**WITHOUT_REFERENCES, card_token="CARD")

        # Когда: ищем транзакцию
        decision = find(complaint, transactions(a_transaction("T1", card_token="CARD-OTHER")))

        # Тогда: TXN_NOT_FOUND
        assert decision.codes == ["TXN_NOT_FOUND"]

    def test_transaction_with_format_error_is_never_an_exact_match(self):
        # Дано: у единственной подходящей транзакции статус не из списка
        complaint = a_valid_complaint(**WITHOUT_REFERENCES)

        # Когда: ищем транзакцию
        decision = find(complaint, transactions(a_transaction("T1", status="UNKNOWN_STATUS")))

        # Тогда: только кандидат
        assert decision.codes == ["NO_EXACT_MATCH"]


class TestValueComparison:
    """«Сравнение значений»."""

    def test_merchant_name_is_compared_ignoring_case(self):
        # Дано: в заявке SHOP, в транзакции shop
        complaint = a_valid_complaint(merchant_name="SHOP")

        # Когда: ищем транзакцию
        result = find(complaint, transactions(a_transaction("T1", merchant_name="shop")))

        # Тогда: это не расхождение
        assert isinstance(result, Match)

    def test_card_token_is_compared_exactly(self):
        # Дано: токен карты отличается только регистром
        complaint = a_valid_complaint(card_token="card")

        # Когда: ищем транзакцию
        decision = find(complaint, transactions(a_transaction("T1", card_token="CARD")))

        # Тогда: расхождение по card_token
        assert param_of(decision, "fields").startswith("card_token")

    def test_empty_field_in_complaint_is_not_a_conflict(self):
        """«Пустое поле в заявке не считается расхождением.»"""
        # Дано: в заявке пустой ARN, у транзакции ARN1
        complaint = a_valid_complaint(acquirer_reference=None)

        # Когда: ищем транзакцию
        result = find(complaint, transactions(a_transaction("T1", acquirer_reference="ARN1")))

        # Тогда: сопоставлено
        assert isinstance(result, Match)
