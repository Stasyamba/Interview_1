"""Control example from the spec: must match row for row."""
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from dispute.cli import FileError, process
from dispute.engine import Complaint, Engine, Txn

ROOT = Path(__file__).resolve().parent.parent

# (complaint_id, source_row) -> (verdict, codes, linked transaction ids)
CONTROL = {
    ("FC-00002", 93): ("AUTO", ["DUPLICATE_MESSAGE"], ["TXN-000002"]),
    ("FC-00001", 99): ("AUTO", ["REPEAT_FOR_TRANSACTION"], ["TXN-000001"]),
    ("FC-00040", 82): ("AUTO", ["REPEAT_FOR_TRANSACTION"], ["TXN-000027"]),
    ("FC-00037", 37): ("AUTO", ["WITHDRAWN"], ["TXN-000040"]),
    ("FC-00023", 62): ("AUTO", ["ALREADY_REFUNDED"], ["TXN-000023"]),
    ("FC-00024", 44): ("AUTO", ["ALREADY_CHARGED_BACK"], ["TXN-000024"]),
    ("FC-00032", 85): ("AUTO", ["TXN_NOT_FOUND"], []),
    ("FC-00021", 22): ("MANUAL", ["TXN_DECLINED"], ["TXN-000021"]),
    ("FC-00022", 75): ("MANUAL", ["TXN_PENDING"], ["TXN-000022"]),
    ("FC-00025", 90): ("MANUAL", ["PARTIAL_REFUND"], ["TXN-000025"]),
    ("FC-00026", 96): ("MANUAL", ["PARTIAL_CHARGEBACK"], ["TXN-000026"]),
    ("FC-00027", 9): ("MANUAL", ["PARTIAL_DISPUTE"], ["TXN-000027"]),
    ("FC-00028", 18): ("MANUAL", ["AMOUNT_EXCEEDS_TRANSACTION"], ["TXN-000028"]),
    ("FC-00029", 84): ("MANUAL", ["DATA_CONFLICT"], ["TXN-000029"]),
    ("FC-00033", 47): ("MANUAL", ["DATA_CONFLICT"], ["TXN-000036", "TXN-000035"]),
    ("FC-00031", 19): ("MANUAL", ["AMBIGUOUS_MATCH"], ["TXN-000031", "TXN-000032", "TXN-000033"]),
    ("FC-00036", 34): ("MANUAL", ["UNCONFIRMED_FRAUD"], ["TXN-000039"]),
    ("FC-00030", 15): ("MANUAL", ["EVIDENCE_REQUIRED"], ["TXN-000030"]),
    ("FC-00034", 11): ("MANUAL", ["EVIDENCE_REQUIRED"], ["TXN-000037"]),
    ("FC-00035", 39): ("MANUAL", ["EVIDENCE_REQUIRED"], ["TXN-000038"]),
}


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    path, complaints, results = process(
        ROOT / "Fraud_Complaints.xlsx", ROOT / "PSP_Transactions.xlsx", out,
        run_time=datetime(2026, 12, 18, 12, 0, 0),
    )
    return path, complaints, results


def test_totals(run):
    _, complaints, results = run
    assert len(results) == 100
    assert Counter(r.verdict for r in results) == {"AUTO": 7, "MANUAL": 93}
    main = Counter(r.reason_codes[0] for r in results
                   if r.reason_codes in (["REFUND_RECOMMENDED"], ["EVIDENCE_REQUIRED"]))
    assert main == {"REFUND_RECOMMENDED": 25, "EVIDENCE_REQUIRED": 58}


def test_control_rows(run):
    _, complaints, results = run
    got = {(c.complaint_id, c.row): (r.verdict, r.reason_codes, [t.id for _, t in r.links])
           for c, r in zip(complaints, results)}
    for key, expected in CONTROL.items():
        assert got[key] == expected, key


def test_rest_is_main_flow_by_transaction_id(run):
    _, complaints, results = run
    for c, r in zip(complaints, results):
        if (c.complaint_id, c.row) in CONTROL:
            continue
        assert r.match_method == "TRANSACTION_ID", c.row
        assert r.reason_codes in (["REFUND_RECOMMENDED"], ["EVIDENCE_REQUIRED"]), c.row


def test_output_file(run):
    path, _, _ = run
    assert path.name == "dispute_verdicts_20261218_120000.xlsx"
    wb = openpyxl.load_workbook(path)
    assert wb.sheetnames == ["Verdicts", "Linked_Transactions", "Run_Info"]
    ws = wb["Verdicts"]
    assert ws.max_row == 101
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref
    assert [r[0] for r in ws.iter_rows(min_row=2, max_col=1, values_only=True)] == \
        sorted(r[0] for r in ws.iter_rows(min_row=2, max_col=1, values_only=True))


# ---------------------------------------------------------------- edge cases not covered by fixtures

def _c(row=2, **kw):
    raw = dict(complaint_id="C1", received_time_utc="2026-10-01 10:00:00", transaction_id="T1",
               purchase_date_utc="2026-09-30", merchant_name="Shop", card_token="CARD",
               disputed_amount=100, currency="EUR", reason="UNRECOGNIZED_TRANSACTION")
    raw.update(kw)
    return Complaint.from_row(row, raw)


def _t(row=2, **kw):
    raw = dict(transaction_id="T1", transaction_time_utc="2026-09-30 08:00:00", merchant_name="shop",
               card_token="CARD", card_scheme="VISA", amount=100, currency="EUR", status="SETTLED")
    raw.update(kw)
    return Txn.from_row(row, raw)


def codes(complaints, txns, **kw):
    return [r.reason_codes for r in Engine(txns, **kw).run(complaints)]


def test_invalid_input_and_unknown_reason():
    assert codes([_c(disputed_amount=0, currency="EURO")], [_t()]) == [["INVALID_INPUT"]]
    assert codes([_c(reason="SOMETHING")], [_t()]) == [["UNKNOWN_REASON"]]


def test_complaint_id_conflict():
    assert codes([_c(), _c(row=3, notes="x")], [_t()]) == [["EVIDENCE_REQUIRED"], ["COMPLAINT_ID_CONFLICT"]]


def test_threshold_strict_and_missing():
    assert codes([_c(disputed_amount=99.99)], [_t(amount=99.99)]) == [["REFUND_RECOMMENDED"]]
    assert codes([_c()], [_t()]) == [["EVIDENCE_REQUIRED"]]
    assert codes([_c(disputed_amount=1)], [_t(amount=1)], thresholds={"USD": Decimal(100)}) == [["EVIDENCE_REQUIRED"]]


def test_txn_inconsistent_keeps_closing_codes_manual():
    r = Engine([_t(refunded_amount=120)]).run([_c()])[0]
    assert r.reason_codes == ["TXN_DATA_INCONSISTENT", "ALREADY_REFUNDED"]
    assert r.verdict == "MANUAL"


def test_no_exact_match_and_attribute_conflict():
    assert codes([_c(transaction_id=None, disputed_amount=50)], [_t()]) == [["NO_EXACT_MATCH"]]
    assert codes([_c(transaction_id="NOPE")], [_t()]) == [["DATA_CONFLICT"]]


def test_file_level_errors(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.append(["complaint_id"])
    bad = tmp_path / "c.xlsx"
    wb.save(bad)
    with pytest.raises(FileError) as e:
        process(bad, ROOT / "PSP_Transactions.xlsx", tmp_path)
    assert "нет обязательных колонок" in str(e.value)
