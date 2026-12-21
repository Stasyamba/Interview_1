"""Спецификация, раздел «Этап 3: сопоставление с транзакцией».

Весь этап — decision/matching.py: find идёт 3.1 → 3.2 → 3.3 и спрашивает базу транзакций через
ports.TransactionRepository (lookup — по ID и ARN, find_by_card_merchant — для 3.3).
Привязки и их роли — domain/model.py (Link, LinkRole, with_links).
"""
import pytest

from dispute.decision import matching
from dispute.domain.model import Match, with_links
from dispute.ports import TransactionRepository
from tests import spec_marks as spec
from tests.builders import WITHOUT_REFERENCES, a_transaction, a_valid_complaint, links_of, param_of, transactions

pytestmark = spec.section("Этап 3: сопоставление с транзакцией")


@spec.item("3.1. По transaction_id",
           implemented_by=[matching.find, matching.conflicting_fields, TransactionRepository.lookup, with_links])
class TestByTransactionId:
    """«Если поле заполнено и такая транзакция есть в файле. Транзакция привязывается с ролью
    REFERENCED_BY_ID. Проверяется согласованность заполненных полей заявки: acquirer_reference,
    card_token, merchant_name, purchase_date_utc, currency. Если acquirer_reference указывает на другую
    существующую транзакцию, она тоже привязывается, с ролью REFERENCED_BY_ARN. Есть хоть одно
    расхождение → DATA_CONFLICT со списком полей, MANUAL. Расхождений нет → сопоставлено, способ
    TRANSACTION_ID.»"""

    def test_found_and_consistent(self):
        """найдена, расхождений нет → сопоставлено по TRANSACTION_ID, роль REFERENCED_BY_ID"""
        # Дано: заявка ссылается на T1, все поля совпадают
        # Когда: ищем транзакцию
        result = matching.find(a_valid_complaint(transaction_id="T1"), transactions(a_transaction("T1")))

        # Тогда: сопоставлено по ID
        assert isinstance(result, Match) and result.method == "TRANSACTION_ID"
        assert links_of(result) == [("REFERENCED_BY_ID", "T1")]

    @pytest.mark.parametrize("field, value_in_complaint", [
        ("acquirer_reference", "ARN-OTHER"),
        ("card_token", "CARD-OTHER"),
        ("merchant_name", "Other shop"),
        ("purchase_date_utc", "2026-09-29"),
        ("currency", "USD"),
    ], ids=["acquirer_reference", "card_token", "merchant_name", "purchase_date_utc", "currency"])
    def test_conflicting_field(self, field, value_in_complaint):
        """расхождение в любом из пяти полей → DATA_CONFLICT с этим полем"""
        # Дано: заявка на T1, но одно поле расходится с транзакцией
        complaint = a_valid_complaint(transaction_id="T1", **{field: value_in_complaint})

        # Когда: ищем транзакцию
        decision = matching.find(complaint, transactions(a_transaction("T1")))

        # Тогда: DATA_CONFLICT на ручной разбор с этим полем
        assert (decision.codes, decision.verdict) == (["DATA_CONFLICT"], "MANUAL")
        assert param_of(decision, "fields").startswith(field)

    def test_arn_of_another_transaction_is_attached_too(self):
        """ARN другой существующей транзакции → она тоже привязывается, REFERENCED_BY_ARN"""
        # Дано: ID указывает на T1, а ARN — на T2
        db = transactions(a_transaction("T1", acquirer_reference="ARN1"),
                          a_transaction("T2", acquirer_reference="ARN2"))

        # Когда: ищем транзакцию
        decision = matching.find(a_valid_complaint(transaction_id="T1", acquirer_reference="ARN2"), db)

        # Тогда: обе привязаны, ARN расходится с T1 → DATA_CONFLICT
        assert links_of(decision) == [("REFERENCED_BY_ID", "T1"), ("REFERENCED_BY_ARN", "T2")]
        assert param_of(decision, "fields").startswith("acquirer_reference")


@spec.item("3.2. По acquirer_reference", implemented_by=[matching.find, TransactionRepository.lookup])
class TestByArn:
    """«Если transaction_id пуст или не найден, а ARN заполнен и найден.»"""

    def test_single_consistent_transaction(self):
        """найдена одна, расхождений нет → сопоставлено по ARN"""
        # Дано: заявка без ID, ARN1 есть у одной транзакции
        complaint = a_valid_complaint(transaction_id=None, acquirer_reference="ARN1")

        # Когда: ищем транзакцию
        result = matching.find(complaint, transactions(a_transaction("T1", acquirer_reference="ARN1")))

        # Тогда: сопоставлено по ARN
        assert isinstance(result, Match) and result.method == "ARN"
        assert links_of(result) == [("REFERENCED_BY_ARN", "T1")]

    def test_transaction_id_filled_but_not_found(self):
        """transaction_id заполнен, но такой нет → DATA_CONFLICT по transaction_id; найденные по ARN привязаны"""
        # Дано: заявка ссылается на несуществующий ID, ARN при этом найден
        complaint = a_valid_complaint(transaction_id="T-UNKNOWN", acquirer_reference="ARN1")

        # Когда: ищем транзакцию
        decision = matching.find(complaint, transactions(a_transaction("T1", acquirer_reference="ARN1")))

        # Тогда: DATA_CONFLICT по transaction_id, T1 приложена
        assert param_of(decision, "fields") == "transaction_id (T-UNKNOWN не найден)"
        assert links_of(decision) == [("REFERENCED_BY_ARN", "T1")]

    def test_arn_of_several_transactions(self):
        """ARN найден у нескольких → AMBIGUOUS_MATCH, MANUAL, все как CANDIDATE"""
        # Дано: у T1 и T2 одинаковый ARN1, в заявке нет ID
        db = transactions(a_transaction("T1", acquirer_reference="ARN1"),
                          a_transaction("T2", acquirer_reference="ARN1"))

        # Когда: ищем транзакцию
        decision = matching.find(a_valid_complaint(transaction_id=None, acquirer_reference="ARN1"), db)

        # Тогда: AMBIGUOUS_MATCH, обе — кандидаты
        assert (decision.codes, decision.verdict) == (["AMBIGUOUS_MATCH"], "MANUAL")
        assert links_of(decision) == [("CANDIDATE", "T1"), ("CANDIDATE", "T2")]

    def test_conflicting_field(self):
        """найдена одна, но поле расходится → DATA_CONFLICT"""
        # Дано: найдена по ARN, но валюта другая
        complaint = a_valid_complaint(transaction_id=None, acquirer_reference="ARN1", currency="USD")

        # Когда: ищем транзакцию
        decision = matching.find(complaint, transactions(a_transaction("T1", acquirer_reference="ARN1")))

        # Тогда: DATA_CONFLICT по валюте
        assert param_of(decision, "fields").startswith("currency")


@spec.item("3.3. По атрибутам",
           implemented_by=[matching.find, TransactionRepository.find_by_card_merchant, TransactionRepository.covers])
class TestByAttributes:
    """«Если ни transaction_id, ни ARN не нашли транзакцию. Точное совпадение — это равенство всех пяти
    полей: card_token, merchant_name, дата, currency и сумма заявки, равная сумме транзакции.»
    Сценарии ниже — строки таблицы «Результат поиска»."""

    def test_one_exact_match(self):
        """одно точное совпадение → сопоставлено, способ ATTRIBUTES, роль MATCHED_BY_ATTRIBUTES"""
        # Дано: в заявке нет ни ID, ни ARN; T1 совпадает по всем пяти полям
        # Когда: ищем транзакцию
        result = matching.find(a_valid_complaint(**WITHOUT_REFERENCES), transactions(a_transaction("T1")))

        # Тогда: сопоставлено по атрибутам
        assert isinstance(result, Match) and result.method == "ATTRIBUTES"
        assert links_of(result) == [("MATCHED_BY_ATTRIBUTES", "T1")]

    def test_one_exact_match_but_filled_reference_not_found(self):
        """одно точное совпадение, но заполненный transaction_id не найден → DATA_CONFLICT, CANDIDATE"""
        # Дано: заполненный transaction_id не найден, а по атрибутам T1 подходит
        complaint = a_valid_complaint(transaction_id="T-UNKNOWN", acquirer_reference=None)

        # Когда: ищем транзакцию
        decision = matching.find(complaint, transactions(a_transaction("T1")))

        # Тогда: DATA_CONFLICT, T1 — кандидат
        assert param_of(decision, "fields") == "transaction_id (T-UNKNOWN не найден)"
        assert links_of(decision) == [("CANDIDATE", "T1")]

    def test_several_exact_matches(self):
        """несколько точных совпадений → AMBIGUOUS_MATCH, MANUAL, все как CANDIDATE"""
        # Дано: две одинаковые транзакции
        # Когда: ищем транзакцию
        decision = matching.find(a_valid_complaint(**WITHOUT_REFERENCES),
                                 transactions(a_transaction("T1"), a_transaction("T2")))

        # Тогда: AMBIGUOUS_MATCH, обе — кандидаты
        assert (decision.codes, decision.verdict) == (["AMBIGUOUS_MATCH"], "MANUAL")
        assert links_of(decision) == [("CANDIDATE", "T1"), ("CANDIDATE", "T2")]

    def test_same_card_and_merchant_without_exact_match(self):
        """точных нет, но есть транзакции карты у мерчанта → NO_EXACT_MATCH, MANUAL, все как CANDIDATE"""
        # Дано: у карты в этом магазине есть T1, но на другую сумму
        complaint = a_valid_complaint(**WITHOUT_REFERENCES, disputed_amount=50)

        # Когда: ищем транзакцию
        decision = matching.find(complaint, transactions(a_transaction("T1", amount=100)))

        # Тогда: NO_EXACT_MATCH, T1 — кандидат
        assert (decision.codes, decision.verdict) == (["NO_EXACT_MATCH"], "MANUAL")
        assert links_of(decision) == [("CANDIDATE", "T1")]

    def test_no_transactions_of_card_at_merchant(self):
        """нет транзакций карты у мерчанта, ненайденных ссылок нет, дата в периоде → TXN_NOT_FOUND, AUTO"""
        # Дано: у этой карты в магазине нет транзакций, ссылок в заявке нет, дата покупки в периоде выгрузки
        complaint = a_valid_complaint(**WITHOUT_REFERENCES, card_token="CARD-OTHER")

        # Когда: ищем транзакцию
        decision = matching.find(complaint, transactions(a_transaction("T1", card_token="CARD")))

        # Тогда: TXN_NOT_FOUND, автоматически, ничего не привязано
        assert (decision.codes, decision.verdict, links_of(decision)) == (["TXN_NOT_FOUND"], "AUTO", [])

    def test_nothing_found_but_reference_filled(self):
        """ничего не найдено, но заполненный transaction_id не найден → DATA_CONFLICT, MANUAL, без привязок"""
        # Дано: заявка ссылается на T9, а у карты нет транзакций у мерчанта
        complaint = a_valid_complaint(transaction_id="T9", acquirer_reference=None, card_token="CARD-OTHER")

        # Когда: ищем транзакцию
        decision = matching.find(complaint, transactions(a_transaction("T1")))

        # Тогда: эмитент назвал транзакцию, которой у нас нет, — на ручной разбор
        assert (decision.codes, decision.verdict, links_of(decision)) == (["DATA_CONFLICT"], "MANUAL", [])
        assert param_of(decision, "fields") == "transaction_id (T9 не найден)"

    def test_nothing_found_and_purchase_outside_export_period(self):
        """ничего не найдено, дата покупки вне периода выгрузки → OUTSIDE_EXPORT_PERIOD, MANUAL"""
        # Дано: выгрузка за 2026-09-30, покупка 2026-08-15, ссылок в заявке нет
        complaint = a_valid_complaint(**WITHOUT_REFERENCES, purchase_date_utc="2026-08-15")

        # Когда: ищем транзакцию
        decision = matching.find(complaint, transactions(a_transaction("T1", card_token="CARD-OTHER")))

        # Тогда: транзакция могла не попасть в выгрузку — на ручной разбор
        assert (decision.codes, decision.verdict) == (["OUTSIDE_EXPORT_PERIOD"], "MANUAL")

    def test_both_reasons_give_both_codes(self):
        """и ненайденная ссылка, и дата вне периода → оба кода"""
        # Дано: ссылка на T9 и покупка вне периода
        complaint = a_valid_complaint(transaction_id="T9", acquirer_reference=None, purchase_date_utc="2026-08-15")

        # Когда: ищем транзакцию
        decision = matching.find(complaint, transactions(a_transaction("T1", card_token="CARD-OTHER")))

        # Тогда: оба кода
        assert decision.codes == ["DATA_CONFLICT", "OUTSIDE_EXPORT_PERIOD"]

    def test_transaction_with_format_error_is_never_exact(self):
        """транзакция с ошибкой формата не бывает точным совпадением, только кандидатом"""
        # Дано: у единственной подходящей транзакции статус не из списка
        # Когда: ищем транзакцию
        decision = matching.find(a_valid_complaint(**WITHOUT_REFERENCES),
                                 transactions(a_transaction("T1", status="UNKNOWN_STATUS")))

        # Тогда: только кандидат
        assert decision.codes == ["NO_EXACT_MATCH"]


@spec.item("Что не участвует в сопоставлении", implemented_by=[matching.find])
class TestNotCompared:
    """«Совпадение только по сумме, дате и мерчанту при другой карте не учитывается. Сумма на этапах
    3.1 и 3.2 не участвует в сопоставлении, её проверяет этап 5.»"""

    def test_other_card_is_not_a_match(self):
        """другая карта — не совпадение, даже если сумма, дата и мерчант совпали"""
        # Дано: T1 совпадает по сумме, дате и мерчанту, но карта другая
        complaint = a_valid_complaint(**WITHOUT_REFERENCES, card_token="CARD")

        # Когда: ищем транзакцию
        decision = matching.find(complaint, transactions(a_transaction("T1", card_token="CARD-OTHER")))

        # Тогда: TXN_NOT_FOUND
        assert decision.codes == ["TXN_NOT_FOUND"]

    def test_amount_is_not_compared_in_3_1(self):
        """в 3.1 сумма не сравнивается"""
        # Дано: сумма заявки больше суммы платежа
        complaint = a_valid_complaint(transaction_id="T1", disputed_amount=150)

        # Когда: ищем транзакцию
        result = matching.find(complaint, transactions(a_transaction("T1", amount=100)))

        # Тогда: всё равно сопоставлено
        assert isinstance(result, Match)
