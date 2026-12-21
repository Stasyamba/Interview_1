"""Спецификация, раздел «Этапы 1–2: валидация и дедупликация».

Этап 1 — decision/validation.py: разбор строки (domain/complaint.py, форматы — domain/parsing.py);
если строка не разобралась, транзакцию для оператора ищет ports.TransactionRepository.lookup.
Этап 2 — decision/dedup.py: первую заявку с тем же complaint_id ему даёт processor (decision/earlier.py).
"""
import pytest

from dispute.decision import dedup, validation
from dispute.decision.earlier import Earlier
from dispute.domain import parsing
from dispute.domain.complaint import REQUIRED_COLUMNS, ValidComplaint, parse_complaint
from dispute.domain.model import Related
from dispute.ports import TransactionRepository
from tests import spec_marks as spec
from tests.builders import (
    a_complaint, a_transaction, a_valid_complaint, an_earlier_decision, earlier_complaints, links_of,
    no_earlier_complaints, param_of, process_complaints, transactions,
)

pytestmark = spec.section("Этапы 1–2: валидация и дедупликация")


@spec.item("Этап 1. Валидация строки",
           implemented_by=[validation.validate, parse_complaint, parsing, TransactionRepository.lookup])
class TestStage1Validation:
    """«Если обязательное поле пустое или значение не соответствует формату (дата не разбирается,
    сумма не больше 0, валюта не из 3 букв), заявка получает INVALID_INPUT, вердикт MANUAL,
    и обработка заканчивается. Если при этом указан transaction_id и такая транзакция есть,
    она прикладывается к заявке для оператора.»"""

    @pytest.mark.parametrize("column", REQUIRED_COLUMNS)
    def test_empty_required_field(self, column):
        """пустое обязательное поле → INVALID_INPUT, MANUAL, поле названо в тексте"""
        # Дано: обязательное поле заполнено одними пробелами
        complaint = a_complaint(**{column: "  "})

        # Когда: проверяем строку
        decision = validation.validate(complaint, transactions())

        # Тогда: INVALID_INPUT на ручной разбор с этим полем
        assert (decision.codes, decision.verdict) == (["INVALID_INPUT"], "MANUAL")
        assert param_of(decision, "fields") == column

    @pytest.mark.parametrize("column, value", [
        ("received_time_utc", "2026-10-01"),
        ("received_time_utc", "01.10.2026 10:00:00"),
        ("purchase_date_utc", "2026-13-01"),
        ("disputed_amount", 0),
        ("disputed_amount", -5),
        ("disputed_amount", "abc"),
        ("disputed_amount", "100.005"),
        ("disputed_amount", "100.00999"),
        ("currency", "EURO"),
        ("currency", "E1R"),
    ], ids=["дата-время без времени", "дата-время в чужом формате", "дата не разбирается",
            "сумма 0", "сумма меньше 0", "сумма не число", "в сумме знаков больше, чем у EUR",
            "лишние знаки в пределах 5 — не шум",
            "валюта из 4 букв", "валюта с цифрой"])
    def test_value_in_wrong_format(self, column, value):
        """значение не в формате колонки → INVALID_INPUT с этим полем"""
        # Дано: значение не в формате колонки
        complaint = a_complaint(**{column: value})

        # Когда: проверяем строку
        decision = validation.validate(complaint, transactions())

        # Тогда: INVALID_INPUT с этим полем
        assert decision.codes == ["INVALID_INPUT"]
        assert param_of(decision, "fields") == column

    @pytest.mark.parametrize("amount, currency, valid", [
        ("100.5", "JPY", False), ("100", "JPY", True), ("1.005", "KWD", True),
    ], ids=["JPY с копейками", "JPY целая", "KWD 3 знака"])
    def test_precision_depends_on_currency_of_complaint(self, amount, currency, valid):
        """сколько знаков допустимо в сумме — решает валюта заявки"""
        # Дано: сумма в валюте с другой точностью, чем у EUR
        # Когда: проверяем строку
        result = validation.validate(a_complaint(disputed_amount=amount, currency=currency), transactions())

        # Тогда: валидна, только если знаков не больше, чем у валюты
        assert isinstance(result, ValidComplaint) is valid

    def test_all_invalid_fields_are_listed(self):
        """в тексте перечислены все поля с ошибкой («где перечислены поля с ошибкой»)"""
        # Дано: сразу два поля с ошибкой
        # Когда: проверяем строку
        decision = validation.validate(a_complaint(card_token="", currency="EURO"), transactions())

        # Тогда: перечислены оба
        assert param_of(decision, "fields") == "card_token, currency"

    @pytest.mark.parametrize("column", ["transaction_id", "acquirer_reference", "notes"])
    def test_empty_optional_field_is_not_an_error(self, column):
        """пустое необязательное поле ошибкой не считается (раздел «Входные данные: файл заявок»)"""
        # Дано: не заполнено необязательное поле
        # Когда: проверяем строку
        result = validation.validate(a_complaint(**{column: None}), transactions())

        # Тогда: заявка валидна и идёт дальше
        assert isinstance(result, ValidComplaint)

    def test_unknown_reason_is_not_a_format_error(self):
        """неизвестный reason — не ошибка формата: он даёт UNKNOWN_REASON на этапе 5"""
        # Дано: reason не из списка спеки
        # Когда: проверяем строку
        result = validation.validate(a_complaint(reason="SOMETHING_ELSE"), transactions())

        # Тогда: заявка валидна
        assert isinstance(result, ValidComplaint)

    def test_transaction_from_transaction_id_is_attached(self):
        """транзакция из transaction_id прикладывается к невалидной заявке для оператора"""
        # Дано: невалидная заявка ссылается на существующую T1
        complaint = a_complaint(currency="", transaction_id="T1")

        # Когда: проверяем строку
        decision = validation.validate(complaint, transactions(a_transaction("T1")))

        # Тогда: T1 приложена с ролью REFERENCED_BY_ID
        assert links_of(decision) == [("REFERENCED_BY_ID", "T1")]

    def test_transaction_found_only_by_arn_is_not_attached(self):
        """транзакция только по ARN не прикладывается — правило говорит лишь о transaction_id"""
        # Дано: невалидная заявка без transaction_id, но с ARN существующей транзакции
        complaint = a_complaint(currency="", transaction_id=None, acquirer_reference="ARN1")

        # Когда: проверяем строку
        decision = validation.validate(complaint, transactions(a_transaction("T1", acquirer_reference="ARN1")))

        # Тогда: ничего не приложено
        assert links_of(decision) == []


@spec.item("Этап 2. Дедупликация", implemented_by=[dedup.check, dedup.differing_fields, Earlier])
class TestStage2Deduplication:
    """«Проверяет, не встречался ли этот complaint_id в более ранней строке.» Таблица условий:
    все поля совпадают → DUPLICATE_MESSAGE, AUTO; хотя бы одно отличается → COMPLAINT_ID_CONFLICT,
    MANUAL. В обоих случаях прикладывается ссылка на первую строку и её связанные транзакции.
    «Первая строка с этим complaint_id обрабатывается как обычно.»"""

    def test_first_row_with_complaint_id_goes_on(self):
        """первая строка с этим complaint_id обрабатывается как обычно"""
        # Дано: заявка C1, раньше такой не было
        complaint = a_valid_complaint(complaint_id="C1")

        # Когда: проверяем на копии
        result = dedup.check(complaint, no_earlier_complaints())

        # Тогда: заявка идёт дальше без изменений
        assert result is complaint

    def test_full_copy_gives_duplicate_message(self):
        """все поля совпадают → DUPLICATE_MESSAGE, AUTO"""
        # Дано: строка 5 с C1 уже обработана; текущая совпадает с ней во всех полях
        first = an_earlier_decision(a_complaint(row=5, complaint_id="C1"))

        # Когда: проверяем на копии
        decision = dedup.check(a_valid_complaint(complaint_id="C1"), earlier_complaints({"C1": first}))

        # Тогда: DUPLICATE_MESSAGE, закрывается автоматически
        assert (decision.codes, decision.verdict) == (["DUPLICATE_MESSAGE"], "AUTO")

    def test_other_fields_give_complaint_id_conflict(self):
        """хотя бы одно поле отличается → COMPLAINT_ID_CONFLICT, MANUAL, со списком отличающихся полей"""
        # Дано: строка 5 с C1 уже обработана; у текущей другие сумма и примечание
        first = an_earlier_decision(a_complaint(row=5, complaint_id="C1"))
        complaint = a_valid_complaint(complaint_id="C1", disputed_amount=50, notes="другое")

        # Когда: проверяем на копии
        decision = dedup.check(complaint, earlier_complaints({"C1": first}))

        # Тогда: конфликт номера на ручной разбор, отличающиеся поля перечислены
        assert (decision.codes, decision.verdict) == (["COMPLAINT_ID_CONFLICT"], "MANUAL")
        assert param_of(decision, "fields") == "disputed_amount, notes"

    def test_refers_to_first_row_and_its_transactions(self):
        """прикладывается ссылка на первую строку и её связанные транзакции"""
        # Дано: к первой строке (5) была привязана T1
        first = an_earlier_decision(a_complaint(row=5, complaint_id="C1"), linked=(a_transaction("T1"),))

        # Когда: приходит её копия
        decision = dedup.check(a_valid_complaint(complaint_id="C1"), earlier_complaints({"C1": first}))

        # Тогда: копия ссылается на строку 5 и получает её T1
        assert decision.related == Related("C1", 5)
        assert links_of(decision) == [("REFERENCED_BY_ID", "T1")]

    def test_fields_are_compared_after_normalization(self):
        """поля сравниваются по правилам «Сравнения значений»: пробелы, регистр валюты, сумма как число"""
        # Дано: копия отличается только пробелами, регистром валюты и записью суммы (100 и 100.0)
        first = an_earlier_decision(a_complaint(row=5, complaint_id="C1"))
        complaint = a_valid_complaint(complaint_id="C1", currency=" eur ", merchant_name="Shop  ",
                                      disputed_amount="100.0")

        # Когда: проверяем на копии
        decision = dedup.check(complaint, earlier_complaints({"C1": first}))

        # Тогда: это полная копия
        assert decision.codes == ["DUPLICATE_MESSAGE"]


@spec.item("Этап 2. Какая строка считается первой", implemented_by=[dedup.check, Earlier])
class TestStage2FirstRow:
    """«Более ранняя строка» — первая в порядке обработки (раздел «Общие правила обработки»)."""

    def test_copies_are_compared_with_the_first_row_not_the_previous_one(self):
        """копия сравнивается с первой строкой, а не с предыдущей"""
        # Дано: первая строка, изменённая и снова точная копия первой
        rows = (a_complaint(row=2), a_complaint(row=3, notes="x"), a_complaint(row=4))

        # Когда: обрабатываем файл
        decisions = process_complaints(*rows, known_transactions=(a_transaction("T1"),))

        # Тогда: изменённая — конфликт, копия первой — дубль со ссылкой на строку 2
        assert [d.codes for d in decisions[1:]] == [["COMPLAINT_ID_CONFLICT"], ["DUPLICATE_MESSAGE"]]
        assert decisions[2].related.row == 2
