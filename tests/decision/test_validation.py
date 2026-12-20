"""decision/validation.py — спека: «Этап 1. Валидация строки» и «Входные данные: файл заявок»."""
import pytest

from dispute.decision.validation import validate
from dispute.domain.complaint import REQUIRED_COLUMNS, ValidComplaint
from dispute.domain.model import Decision
from tests.builders import complaint_row, repo, txn


def rejected_fields(**overrides) -> str:
    result = validate(complaint_row(**overrides), repo(txn()))
    assert isinstance(result, Decision)
    assert result.codes == ["INVALID_INPUT"] and result.verdict == "MANUAL"
    return result.findings[0].params["fields"]


@pytest.mark.parametrize("column", REQUIRED_COLUMNS)
def test_empty_required_field_is_invalid_input(column):
    assert rejected_fields(**{column: "  "}) == column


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
def test_value_in_wrong_format_is_invalid_input(column, value):
    assert rejected_fields(**{column: value}) == column


def test_all_invalid_fields_are_listed():
    assert rejected_fields(card_token="", currency="EURO") == "card_token, currency"


@pytest.mark.parametrize("column", ["transaction_id", "acquirer_reference", "notes"])
def test_empty_optional_field_is_not_an_error(column):
    assert isinstance(validate(complaint_row(**{column: None}), repo()), ValidComplaint)


def test_unknown_reason_is_not_invalid_input():
    """«Неизвестное значение reason даёт причину UNKNOWN_REASON» — это этап 5, не валидация."""
    assert isinstance(validate(complaint_row(reason="SOMETHING_ELSE"), repo()), ValidComplaint)


def test_transaction_found_by_id_is_attached_for_operator():
    """«Если при этом указан transaction_id и такая транзакция есть, она прикладывается к заявке»"""
    result = validate(complaint_row(currency=""), repo(txn()))
    assert [(link.role, link.transaction.label) for link in result.links] == [("REFERENCED_BY_ID", "T1")]


def test_transaction_found_only_by_arn_is_not_attached():
    """Прикладывается только транзакция из transaction_id, не из ARN."""
    result = validate(complaint_row(currency="", transaction_id=None), repo(txn()))
    assert result.links == ()
