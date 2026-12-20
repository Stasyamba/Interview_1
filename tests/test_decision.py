"""Модуль решений по этапам — без файлов, на InMemoryTransactions."""
from decimal import Decimal

from types import MappingProxyType

from dispute.adapters.transactions_xlsx import InMemoryTransactions
from dispute.decision.processor import process
from dispute.domain.rows import RawRow
from dispute.domain.settings import Settings
from dispute.domain.transaction import CorruptTransaction, parse_transaction


def complaint(row=2, **kw):
    values = dict(complaint_id="C1", received_time_utc="2026-10-01 10:00:00", transaction_id="T1",
                  purchase_date_utc="2026-09-30", merchant_name="Shop", card_token="CARD",
                  disputed_amount=100, currency="EUR", reason="UNRECOGNIZED_TRANSACTION")
    values.update(kw)
    return RawRow.of(row, values)


def txn(row=2, **kw):
    values = dict(transaction_id="T1", acquirer_reference="ARN1", transaction_time_utc="2026-09-30 08:00:00",
                  merchant_name="shop", card_token="CARD", card_scheme="VISA", amount=100,
                  currency="EUR", status="SETTLED")
    values.update(kw)
    return parse_transaction(RawRow.of(row, values))


def decide(complaints, txns, settings=None):
    return process(tuple(complaints), InMemoryTransactions(txns), settings or Settings())


def codes(complaints, txns, settings=None):
    return [d.codes for d in decide(complaints, txns, settings)]


# 1. валидация ---------------------------------------------------------------

def test_invalid_input_lists_fields_and_attaches_txn():
    [d] = decide([complaint(disputed_amount=0, currency="EURO")], [txn()])
    assert d.codes == ["INVALID_INPUT"]
    assert "disputed_amount, currency" in d.texts[0]
    assert [link.role for link in d.links] == ["REFERENCED_BY_ID"]


def test_unknown_reason_is_not_invalid_input():
    assert codes([complaint(reason="SOMETHING")], [txn()]) == [["UNKNOWN_REASON"]]


# 2. дедупликация ------------------------------------------------------------

def test_copy_and_conflicting_copy():
    assert codes([complaint(), complaint(row=3)], [txn()])[1] == ["DUPLICATE_MESSAGE"]
    assert codes([complaint(), complaint(row=3, notes="x")], [txn()])[1] == ["COMPLAINT_ID_CONFLICT"]


def test_earlier_by_time_not_by_row():
    later_in_file_but_earlier = complaint(row=3, received_time_utc="2026-09-30 10:00:00")
    assert codes([complaint(notes="a"), later_in_file_but_earlier], [txn()]) == \
        [["COMPLAINT_ID_CONFLICT"], ["EVIDENCE_REQUIRED"]]


# 3. сопоставление -----------------------------------------------------------

def test_match_by_arn_and_attributes():
    [d] = decide([complaint(transaction_id=None, acquirer_reference="ARN1")], [txn()])
    assert d.match.method == "ARN"
    [d] = decide([complaint(transaction_id=None)], [txn()])
    assert d.match.method == "ATTRIBUTES"


def test_empty_field_is_not_a_conflict_but_mismatch_is():
    assert codes([complaint(acquirer_reference=None)], [txn()]) == [["EVIDENCE_REQUIRED"]]
    assert codes([complaint(merchant_name="SHOP")], [txn()]) == [["EVIDENCE_REQUIRED"]]
    assert codes([complaint(card_token="OTHER")], [txn()]) == [["DATA_CONFLICT"]]


def test_attribute_outcomes():
    assert codes([complaint(transaction_id="NOPE")], [txn()]) == [["DATA_CONFLICT"]]
    assert codes([complaint(transaction_id=None, disputed_amount=50)], [txn()]) == [["NO_EXACT_MATCH"]]
    assert codes([complaint(transaction_id=None)], [txn(), txn(row=3, transaction_id="T2")]) == [["AMBIGUOUS_MATCH"]]
    assert codes([complaint(transaction_id=None, card_token="X")], [txn()]) == [["TXN_NOT_FOUND"]]


# 4. повтор ------------------------------------------------------------------

def test_repeat_counts_manual_first_but_not_unmatched():
    first_manual = complaint(complaint_id="C1", disputed_amount=50)              # PARTIAL_DISPUTE
    second = complaint(row=3, complaint_id="C2", received_time_utc="2026-10-02 10:00:00")
    assert codes([first_manual, second], [txn()])[1] == ["REPEAT_FOR_TRANSACTION"]

    unmatched = complaint(complaint_id="C1", card_token="OTHER")                 # DATA_CONFLICT
    assert codes([unmatched, second], [txn()])[1] == ["EVIDENCE_REQUIRED"]


# 5. оценка ------------------------------------------------------------------

def test_withdrawn_short_circuits():
    assert codes([complaint(reason="WITHDRAWN")], [txn(status="DECLINED")]) == [["WITHDRAWN"]]


def test_closing_code_with_manual_code_is_manual():
    [d] = decide([complaint()], [txn(refunded_amount=120)])
    assert d.codes == ["TXN_DATA_INCONSISTENT", "ALREADY_REFUNDED"]
    assert d.verdict == "MANUAL"


def test_only_closing_codes_is_auto():
    [d] = decide([complaint()], [txn(status="REFUNDED", refunded_amount=100)])
    assert (d.codes, d.verdict) == (["ALREADY_REFUNDED"], "AUTO")


def test_threshold_strict_and_missing():
    assert codes([complaint(disputed_amount=99.99)], [txn(amount=99.99)]) == [["REFUND_RECOMMENDED"]]
    assert codes([complaint()], [txn()]) == [["EVIDENCE_REQUIRED"]]
    usd_only = Settings(refund_thresholds=MappingProxyType({"USD": Decimal(100)}))
    assert codes([complaint(disputed_amount=1)], [txn(amount=1)], usd_only) == [["EVIDENCE_REQUIRED"]]


# повреждённая транзакция -------------------------------------------------------

def test_corrupt_transaction_is_found_by_id_but_goes_to_manual():
    corrupt = txn(amount="abc")
    assert isinstance(corrupt, CorruptTransaction)
    [d] = decide([complaint()], [corrupt])
    assert (d.codes, d.verdict, d.match.method) == (["TXN_DATA_INCONSISTENT"], "MANUAL", "TRANSACTION_ID")
    assert "amount" in d.texts[0]


def test_corrupt_transaction_is_never_an_exact_attribute_match():
    assert codes([complaint(transaction_id=None)], [txn(status="WHATEVER")]) == [["NO_EXACT_MATCH"]]


# неизменяемость -------------------------------------------------------------

def test_decisions_are_immutable():
    import dataclasses
    import pytest
    [d] = decide([complaint()], [txn()])
    with pytest.raises(dataclasses.FrozenInstanceError):
        d.findings = ()
    with pytest.raises(TypeError):
        d.source.values["complaint_id"] = "X"
