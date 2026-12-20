"""Модуль decision/validation.py.

Спека: «Этап 1. Валидация строки» и формат колонок в «Входные данные: файл заявок».
"""
import pytest

from dispute.decision.validation import validate
from dispute.domain.complaint import REQUIRED_COLUMNS, ValidComplaint
from tests.builders import a_complaint, a_transaction, links_of, param_of, transactions


@pytest.mark.parametrize("column", REQUIRED_COLUMNS)
def test_empty_required_field_gives_invalid_input(column):
    # Дано: в заявке не заполнено обязательное поле (одни пробелы)
    complaint = a_complaint(**{column: "  "})

    # Когда: проверяем строку
    decision = validate(complaint, transactions())

    # Тогда: INVALID_INPUT на ручной разбор, в тексте — это поле
    assert (decision.codes, decision.verdict) == (["INVALID_INPUT"], "MANUAL")
    assert param_of(decision, "fields") == column


@pytest.mark.parametrize("column, value", [
    ("received_time_utc", "2026-10-01"),
    ("received_time_utc", "01.10.2026 10:00:00"),
    ("purchase_date_utc", "2026-13-01"),
    ("disputed_amount", 0),
    ("disputed_amount", -5),
    ("disputed_amount", "abc"),
    ("currency", "EURO"),
    ("currency", "E1R"),
], ids=lambda v: str(v))
def test_value_in_wrong_format_gives_invalid_input(column, value):
    # Дано: значение не в формате колонки
    complaint = a_complaint(**{column: value})

    # Когда: проверяем строку
    decision = validate(complaint, transactions())

    # Тогда: INVALID_INPUT с этим полем
    assert decision.codes == ["INVALID_INPUT"]
    assert param_of(decision, "fields") == column


def test_all_invalid_fields_are_listed_together():
    # Дано: сразу два поля с ошибкой
    complaint = a_complaint(card_token="", currency="EURO")

    # Когда: проверяем строку
    decision = validate(complaint, transactions())

    # Тогда: в тексте перечислены оба
    assert param_of(decision, "fields") == "card_token, currency"


@pytest.mark.parametrize("column", ["transaction_id", "acquirer_reference", "notes"])
def test_empty_optional_field_is_not_an_error(column):
    """«Пустое необязательное поле ошибкой не считается.»"""
    # Дано: не заполнено необязательное поле
    complaint = a_complaint(**{column: None})

    # Когда: проверяем строку
    result = validate(complaint, transactions())

    # Тогда: заявка валидна и идёт дальше
    assert isinstance(result, ValidComplaint)


def test_unknown_reason_is_left_for_stage_5():
    """«Неизвестное значение reason даёт причину UNKNOWN_REASON» — это этап 5, не ошибка формата."""
    # Дано: reason не из списка спеки
    complaint = a_complaint(reason="SOMETHING_ELSE")

    # Когда: проверяем строку
    result = validate(complaint, transactions())

    # Тогда: заявка валидна
    assert isinstance(result, ValidComplaint)


def test_transaction_from_transaction_id_is_attached_for_operator():
    """«Если при этом указан transaction_id и такая транзакция есть, она прикладывается к заявке.»"""
    # Дано: невалидная заявка ссылается на существующую T1
    complaint = a_complaint(currency="", transaction_id="T1")

    # Когда: проверяем строку
    decision = validate(complaint, transactions(a_transaction("T1")))

    # Тогда: T1 приложена с ролью REFERENCED_BY_ID
    assert links_of(decision) == [("REFERENCED_BY_ID", "T1")]


def test_transaction_found_only_by_arn_is_not_attached():
    # Дано: невалидная заявка без transaction_id, но с ARN существующей транзакции
    complaint = a_complaint(currency="", transaction_id=None, acquirer_reference="ARN1")

    # Когда: проверяем строку
    decision = validate(complaint, transactions(a_transaction("T1", acquirer_reference="ARN1")))

    # Тогда: ничего не приложено — правило только про transaction_id
    assert links_of(decision) == []
